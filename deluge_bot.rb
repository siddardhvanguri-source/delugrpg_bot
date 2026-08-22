#!/usr/bin/env ruby
# frozen_string_literal: true

require 'selenium-webdriver'
require 'csv'
require 'json'
require 'fileutils'
require 'date'
require 'time'          # <-- FIXES iso8601 error
require 'tempfile'
require 'set'

# ------------------------------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------------------------------
CONFIG = {
  csv_file:      'encounter_log.csv',
  json_file:     'encounter_stats.json',
  legendary_csv: File.expand_path('full_delugerpg_legendary_list.csv'),

  min_step_delay:  0.9,
  max_step_delay:  1.8,
  long_break_min:  5.0,
  long_break_max:  10.0,
  long_break_prob: 0.06,

  focus_click_x: 630,
  focus_click_y: 480,
  focus_every:   20,
  map_timeout:   300,

  auto_catch:          true,
  auto_select_map:     'overworld10',
  pause_on_target:     true,
  hunt_target:         '',
  track_positions:     false,
}.freeze

KNOWN_VARIANTS = Set.new(%w[
  normal shiny retro custom mirage chrome negative ghost legendary
  dark delta shadow crystal metallic jade
])

RARE_VARIANTS = Set.new(%w[
  shiny retro custom mirage chrome negative ghost dark delta
  shadow crystal metallic jade
])

$stop = false
$legendary_pokemon = Set.new

$stats = {
  total_steps: 0, total_encounters: 0,
  legendaries: 0, shinies: 0, custom: 0, rares: 0,
  session_start: Time.now.iso8601,
  last_encounter: nil,
  encounter_types: {},
  positions: []
}

# ------------------------------------------------------------------------------
def notify(msg)
  system("say '#{msg}' &") if RUBY_PLATFORM =~ /darwin/
  system("notify-send 'DelugeBot' '#{msg}' &") if `which notify-send`.chomp != ''
rescue
  nil
end

def load_legendary_list
  path = CONFIG[:legendary_csv]
  if File.exist?(path)
    begin
      CSV.foreach(path, headers: true) do |row|
        $legendary_pokemon.add(row[0].strip.downcase) if row[0]
      end
      puts "[config] ✓ Loaded #{$legendary_pokemon.size} legendaries from #{path}"
      return
    rescue => e
      puts "[config] Could not load #{path}: #{e}"
    end
  else
    puts "[config] Legendary list not found at #{path}"
  end
  puts '[config] WARNING: legendary list not loaded'
end

def init_csv
  unless File.exist?(CONFIG[:csv_file])
    CSV.open(CONFIG[:csv_file], 'w') do |csv|
      csv << %w[step name variant legendary shiny pos_x pos_y timestamp]
    end
    puts "[csv] Created #{CONFIG[:csv_file]}"
  else
    puts "[csv] Appending to #{CONFIG[:csv_file]}"
  end
end

def log_encounter(step, name, variant, legendary, shiny, position)
  px, py = position ? [position[0], position[1]] : ['', '']
  CSV.open(CONFIG[:csv_file], 'a') do |csv|
    csv << [step, name, variant, legendary, shiny, px, py, Time.now.iso8601]
  end
end

def save_stats
  $stats[:session_duration] = (Time.now - Time.iso8601($stats[:session_start])).to_s
  File.write(CONFIG[:json_file], JSON.pretty_generate($stats))
  puts "[stats] Saved → #{CONFIG[:json_file]}"
end

def load_stats
  return unless File.exist?(CONFIG[:json_file])
  begin
    data = JSON.parse(File.read(CONFIG[:json_file]), symbolize_names: true)
    $stats = data
    puts '[stats] Loaded previous session'
  rescue => e
    puts "[stats] Load failed: #{e}"
  end
end

def print_stats
  puts "\n" + '=' * 60
  puts "  STATISTICS"
  puts '=' * 60
  puts "  Total Steps   : #{$stats[:total_steps]}"
  puts "  Encounters    : #{$stats[:total_encounters]}"
  puts "  Legendaries   : #{$stats[:legendaries]} ⭐"
  puts "  Shinies       : #{$stats[:shinies]} ✨"
  puts "  Custom        : #{$stats[:custom]} 🎨"
  puts "  Other Rares   : #{$stats[:rares]}"
  puts '=' * 60 + "\n"
end

# ------------------------------------------------------------------------------
# BROWSER (Selenium 3 compatible)
# ------------------------------------------------------------------------------
def launch_browser(profile_dir = nil)
  caps = Selenium::WebDriver::Remote::Capabilities.chrome(
    'goog:chromeOptions' => {
      args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-automation'],
      excludeSwitches: ['enable-automation'],
      useAutomationExtension: false
    }
  )
  if profile_dir && Dir.exist?(profile_dir)
    caps['goog:chromeOptions'][:args] << "--user-data-dir=#{profile_dir}"
  end
  driver = Selenium::WebDriver.for(:chrome, desired_capabilities: caps)
  driver.manage.window.resize_to(1200, 800)
  driver
end

def focus_game(driver)
  driver.action.move_to_location(CONFIG[:focus_click_x], CONFIG[:focus_click_y]).click.perform
  driver.execute_script('(document.querySelector("canvas") || document.body).focus();')
rescue
  nil
end

def get_live_url(driver)
  driver.current_url
rescue
  ''
end

# ------------------------------------------------------------------------------
# MOVEMENT (JavaScript dispatched arrow keys)
# ------------------------------------------------------------------------------
def press_arrow(driver, direction, hold_ms = 80)
  key_map = {
    'left'  => 'ArrowLeft',
    'right' => 'ArrowRight',
    'up'    => 'ArrowUp',
    'down'  => 'ArrowDown'
  }
  key = key_map[direction]
  driver.execute_script(<<~JS, key, hold_ms)
    var key = arguments[0];
    var hold_ms = arguments[1];
    var target = document.activeElement || document.body;
    var opts = { key: key, code: key, bubbles: true };
    target.dispatchEvent(new KeyboardEvent('keydown', opts));
    setTimeout(function() {
      target.dispatchEvent(new KeyboardEvent('keyup', opts));
    }, hold_ms);
  JS
  sleep(hold_ms / 1000.0)
rescue => e
  puts "[move] Error: #{e}"
end

# ------------------------------------------------------------------------------
# MAP & LOGIN
# ------------------------------------------------------------------------------
def check_map_present(driver)
  url = get_live_url(driver).downcase
  return true if url.include?('/map/') && !url.include?('/maps')
  return true if driver.find_elements(tag_name: 'canvas').any?
  body = driver.find_element(tag_name: 'body').text.downcase
  ['keyboard navigation', 'arrow keys', 'users on this map'].any? { |k| body.include?(k) }
rescue
  false
end

def check_map_selection_page(driver)
  url = get_live_url(driver).downcase
  url.include?('/maps') || url.include?('choose') || url.include?('select')
rescue
  false
end

def auto_select_map(driver, map_name)
  puts "[map] Auto-selecting '#{map_name}'..."
  selector = "a[href*='/map/#{map_name}'], a[href*='#{map_name}']"
  links = driver.find_elements(:css, selector)
  if links.any?
    links.first.click
    puts "[✓] Selected #{map_name}"
    return true
  end
  puts "[map] Link not found for #{map_name}"
  false
rescue => e
  puts "[map] Error: #{e}"
  false
end

def wait_for_map(driver, timeout = CONFIG[:map_timeout])
  puts '[map] Waiting for map...'
  start = Time.now
  while Time.now - start < timeout
    return true if check_map_present(driver)
    if CONFIG[:auto_select_map] && check_map_selection_page(driver)
      auto_select_map(driver, CONFIG[:auto_select_map])
      sleep 2
    end
    sleep 1
    print '.' if (Time.now - start).to_i % 30 == 0
  end
  puts "\n[❌] Map not detected."
  notify('Map not detected.')
  false
end

def check_login_status(driver)
  return false if driver.find_elements(css: 'input[type="password"]').any?
  %w[a[href*="logout"] .logout .user-info .profile-link].each do |sel|
    return true if driver.find_elements(css: sel).any?
  end
  body = driver.find_element(tag_name: 'body').text.downcase
  body.include?('logout') || body.include?('my profile') || body.include?('trainer name')
rescue
  false
end

# ------------------------------------------------------------------------------
# ENCOUNTER DETECTION (robust)
# ------------------------------------------------------------------------------
def wait_for_encounter_panel(driver, timeout_sec = 2.0)
  start = Time.now
  while Time.now - start < timeout_sec
    # 1) Image strategy (#pokemonimg)
    begin
      img = driver.find_element(id: 'pokemonimg')
      if img.displayed? && (src = img.attribute('src')) && !src.empty?
        src = "https:#{src}" if src.start_with?('//')
        parts = src.split('/')
        filename = parts.last.sub(/\.png$/i, '')
        folder = parts[-2].downcase
        name = filename.gsub(/-[fmFM]$/, '').gsub(/-\d+$/, '')
        name = name.gsub(/[-_]/, ' ').strip.downcase
        if !name.empty?
          name = name.split.map(&:capitalize).join(' ')
          variant = KNOWN_VARIANTS.include?(folder) ? folder : 'normal'
          return { name: name, variant: variant, source: 'image' }
        end
      end
    rescue Selenium::WebDriver::Error::NoSuchElementError
    end

    # 2) Text strategy
    script = <<~JS
      const appearedElem = Array.from(document.querySelectorAll('*')).find(el => {
        const text = el.innerText || '';
        if (!/Appeared!/i.test(text)) return false;
        const style = window.getComputedStyle(el);
        return style.display !== 'none' && style.visibility !== 'hidden';
      });
      if (!appearedElem) return null;
      const catchBtn = Array.from(document.querySelectorAll('a, button, input[type="submit"], input[type="button"]')).find(btn => {
        const txt = (btn.innerText || btn.value || '').toLowerCase();
        return txt.includes('catch it') || txt.includes('catch');
      });
      if (!catchBtn) return null;
      const raw = appearedElem.innerText || appearedElem.textContent;
      const match = raw.match(/^(.+?)\\s+Appeared!/i);
      if (!match) return null;
      let full = match[1].trim();
      let words = full.split(/\\s+/);
      let variant = 'normal';
      let name = full;
      const known = new Set(#{KNOWN_VARIANTS.to_a.to_json});
      if (words.length > 1 && known.has(words[0].toLowerCase())) {
        variant = words[0].toLowerCase();
        name = words.slice(1).join(' ');
      }
      name = name.split(' ').map(w => w[0].toUpperCase() + w.slice(1).toLowerCase()).join(' ');
      return { name: name, variant: variant };
    JS
    result = driver.execute_script(script)
    if result && result['name']
      return { name: result['name'], variant: result['variant'], source: 'text' }
    end

    sleep 0.1
  end
  nil
end

def detect_encounter(driver)
  default = {
    name: nil, variant: 'normal',
    legendary: false, shiny: false, custom: false, rare: false,
    panel_open: false
  }
  enc = wait_for_encounter_panel(driver, 2.0)
  return default unless enc && enc[:name]

  name = enc[:name]
  variant = enc[:variant]
  legendary = $legendary_pokemon.include?(name.downcase)
  shiny = variant == 'shiny'
  custom = variant == 'custom'
  rare = RARE_VARIANTS.include?(variant) && !shiny && !custom

  {
    name: name,
    variant: variant,
    legendary: legendary,
    shiny: shiny,
    custom: custom,
    rare: rare,
    panel_open: true
  }
end

def wait_for_encounter_to_end(driver, timeout = 30)
  start = Time.now
  while Time.now - start < timeout
    script = <<~JS
      const img = document.getElementById('pokemonimg');
      if (img && window.getComputedStyle(img).display !== 'none' && img.src) return true;
      const appearedElem = Array.from(document.querySelectorAll('*')).find(el => {
        const text = el.innerText || '';
        if (!/Appeared!/i.test(text)) return false;
        const style = window.getComputedStyle(el);
        return style.display !== 'none' && style.visibility !== 'hidden';
      });
      return !!appearedElem;
    JS
    has_encounter = driver.execute_script(script)
    return true unless has_encounter
    sleep 0.5
  end
  false
end

# ------------------------------------------------------------------------------
# AUTO-CATCH
# ------------------------------------------------------------------------------
def try_auto_catch(driver)
  script = <<~JS
    const catchBtn = Array.from(document.querySelectorAll('a, button, input[type="submit"], input[type="button"]')).find(btn => {
      const txt = (btn.innerText || btn.value || '').toLowerCase();
      return txt.includes('catch it') || txt.includes('catch');
    });
    if (catchBtn) { catchBtn.click(); return true; }
    return false;
  JS
  clicked = driver.execute_script(script)
  if clicked
    puts '[auto-catch] Clicked catch button.'
    sleep 1.5
  end
  clicked
rescue => e
  puts "[auto-catch] Error: #{e}"
  false
end

def get_position(driver)
  script = <<~JS
    const el = document.querySelector('[data-position]') ||
               document.querySelector('.player-pos') ||
               document.querySelector('#map_coords');
    if (!el) return null;
    const coords = el.innerText.trim().split(',').map(Number);
    return coords.length === 2 ? coords : null;
  JS
  res = driver.execute_script(script)
  res ? [res[0], res[1]] : nil
rescue
  nil
end

# ------------------------------------------------------------------------------
# MAIN
# ------------------------------------------------------------------------------
def main
  puts "\n" + '=' * 60
  puts '  🎮 DELUGE RPG BOT — RUBY EDITION (Selenium 3) 🎮'
  puts '=' * 60
  puts '  Detection: #pokemonimg.src + text "Appeared!" + catch button'
  puts '  Commands:  Ctrl+C to quit'
  puts '=' * 60 + "\n"

  init_csv
  load_stats
  load_legendary_list

  trap('INT') do
    puts "\n[bot] Interrupt received. Stopping..."
    $stop = true
  end

  original_profile = File.expand_path('deluge_profile')
  tmp_root = nil
  active_profile = nil
  if Dir.exist?(original_profile)
    tmp_root = Dir.mktmpdir('deluge_tmp_')
    dest = File.join(tmp_root, 'profile')
    FileUtils.cp_r(original_profile, dest)
    active_profile = dest
    puts '[profile] Using copied profile'
  else
    active_profile = original_profile
  end

  puts '[browser] Starting...'
  driver = launch_browser(active_profile)
  driver.get('https://www.delugerpg.com/')

  notify('Please log in to your account')
  puts '[setup] Waiting for login...'
  until check_login_status(driver) || $stop
    sleep 1
  end
  return if $stop
  puts '[✓] Logged in'
  notify('Login successful. Navigate to a map.')

  unless wait_for_map(driver)
    driver.quit
    return
  end

  notify('Map detected. Starting bot.')
  focus_game(driver)

  step = 0
  patrol_dir = %w[left right up down].sample
  patrol_remaining = rand(4..9)
  last_name = nil
  in_encounter = false

  puts "\n  step   │        result         │ name                      │ variant"
  puts '  ──────┼────────────────────────┼───────────────────────────┼──────────'

  loop do
    break if $stop

    # Map recovery
    unless check_map_present(driver)
      if CONFIG[:auto_select_map] && check_map_selection_page(driver)
        auto_select_map(driver, CONFIG[:auto_select_map])
        sleep 2
        next
      end
      puts "\n[!] Map lost. Waiting for recovery..."
      notify('Map lost.')
      until check_map_present(driver) || $stop
        if CONFIG[:auto_select_map] && check_map_selection_page(driver)
          auto_select_map(driver, CONFIG[:auto_select_map])
        end
        sleep 1
      end
      break if $stop
      puts '[✓] Map restored. Resuming.'
      focus_game(driver)
    end

    if step % CONFIG[:focus_every] == 0
      focus_game(driver)
    end

    # ----------------- MOVEMENT & DETECTION -----------------
    unless in_encounter
      step += 1
      $stats[:total_steps] = step

      if patrol_remaining <= 0
        patrol_dir = %w[left right up down].sample
        patrol_remaining = rand(4..9)
        sleep(rand(0.2..0.5))
      end

      press_arrow(driver, patrol_dir, rand(60..110))
      patrol_remaining -= 1

      # Poll for encounter
      enc = detect_encounter(driver)

      unless enc[:panel_open]
        puts "  %6d │ %-22s │" % [step, 'no encounter']
        delay = rand(CONFIG[:min_step_delay]..CONFIG[:max_step_delay])
        delay = rand(CONFIG[:long_break_min]..CONFIG[:long_break_max]) if rand < CONFIG[:long_break_prob]
        sleep(delay)
        next
      end

      # Encounter found
      name = enc[:name]
      variant = enc[:variant]
      legendary = enc[:legendary]
      shiny = enc[:shiny]
      custom = enc[:custom]
      rare = enc[:rare]

      if name == last_name
        sleep 1
        next
      end

      last_name = name
      $stats[:total_encounters] += 1
      $stats[:legendaries] += 1 if legendary
      $stats[:shinies] += 1 if shiny
      $stats[:custom] += 1 if custom
      $stats[:rares] += 1 if rare && !shiny && !custom

      pos = get_position(driver) if CONFIG[:track_positions]
      log_encounter(step, name, variant, legendary, shiny, pos)

      label = if legendary
                '✨ LEGENDARY'
              elsif shiny
                '🌟 SHINY'
              elsif custom
                '🎨 CUSTOM'
              elsif rare
                "⭐ RARE (#{variant})"
              else
                'Common'
              end

      is_hunt = !CONFIG[:hunt_target].empty? && name.downcase.include?(CONFIG[:hunt_target].downcase)
      label = "🎯 HUNT (#{label})" if is_hunt

      puts "  %6d │ %-22s │ %-25s │ %s" % [step, label, name, variant]

      if legendary || shiny || custom || rare || is_hunt
        $stats[:last_encounter] = { name: name, step: step, time: Time.now.iso8601 }
        puts "\n" + '!' * 62
        puts "  🚨 TARGET LOCKED: #{name}  [#{variant}]"
        puts "  📍 #{label}  |  Step ##{step}"
        puts '!' * 62 + "\n"
        notify("Alert. Target spotted. #{variant} #{name}.")

        if CONFIG[:auto_catch]
          puts '[bot] Auto-catch attempt…'
          try_auto_catch(driver)
          sleep 2
        end

        if CONFIG[:pause_on_target]
          print '  >> Bot PAUSED — complete the capture in your browser.'
          print "\n  >> Press ENTER here to resume walking…"
          $stdin.gets
          puts '[▶] Resuming…'
          focus_game(driver)
        end
      else
        puts "  >> Non-target encounter (#{name}), waiting for it to close..."
        wait_for_encounter_to_end(driver)
        puts '  >> Encounter ended. Resuming movement.'
        focus_game(driver)
      end

      in_encounter = true
    else
      # Already in encounter – check if ended
      enc = detect_encounter(driver)
      unless enc[:panel_open]
        puts '  >> Encounter panel closed. Resuming movement.'
        in_encounter = false
        last_name = nil
      end
      sleep 1
    end

    print_stats if step % 100 == 0
  end

  print_stats
  save_stats
  puts "[bot] Log → #{CONFIG[:csv_file]}"
  driver.quit
  FileUtils.rm_rf(tmp_root) if tmp_root && Dir.exist?(tmp_root)
  puts '[bot] Cleaned up. Goodbye! 👋'
end

# ------------------------------------------------------------------------------
if __FILE__ == $PROGRAM_NAME
  main
end