-- HanCast / 小柿子。MPV 内置菜单和现有 ModernZ 控制条共用这些动作。
local mp = require "mp"
local input = require "mp.input"
local utils = require "mp.utils"
local dir, base = mp.get_script_directory(), os.getenv("LOCALAPPDATA")
if not dir or not base then return end
local python = utils.join_path(base, "Programs/Python/Python311/python.exe")
local adb = utils.join_path(base, "Android/Sdk/platform-tools/adb.exe")
local bridge = utils.join_path(dir, "bridge.py")
-- 纯 DLNA 为默认模式。旧手机控制版本需单独安装桥接程序并显式启用。
local dlna_only = not (utils.file_info(utils.join_path(dir, "use-phone-controls")) and utils.file_info(bridge))
local settings_file = utils.join_path(dir, "skips.json")
local speed = dofile(utils.join_path(dir, "panel_speed.lua"))
local panel
local remote = dofile(utils.join_path(dir, "remote.lua"))
local queue = dofile(utils.join_path(dir, "queue.lua"))
local state = "user-data/hancast-xsz"
local prefs = {}
local file = io.open(settings_file, "r")
if file then
    local data = utils.parse_json(file:read("*a"))
    if type(data) == "table" then prefs = data end
    file:close()
end

local enabled = true
local generation, timer, job = 0, nil, nil
local playing, title, position, duration = false, nil, nil, nil
local intro_done, outro_done = false, false
local pending_outro = false
local menu, switch, episode_list

local function episode(name)
    if not name then return end
    local show, part = name:match("^%s*(.-)%s*第%s*(%d+)%s*集%s*$")
    if show and show ~= "" then return show, tonumber(part) end
end

local function seconds(key)
    local show = episode(title)
    local value = show and type(prefs[show]) == "table" and tonumber(prefs[show][key])
    return value and value >= 0 and value <= 600 and value or 0
end

local function report(status)
    mp.set_property_native(state, {enabled=enabled, status=status, queued=queue.count,
        preparing=queue.busy(), dlna_only=dlna_only and not remote.ip, phone_count=remote.total(title) or 0, intro=seconds("intro"),
        outro=seconds("outro"), episode=select(2, episode(title)) or 0})
    if panel then panel.refresh() end
end

local function show_time(sec)
    return ("%d:%02d"):format(math.floor(sec / 60), math.floor(sec % 60))
end

local function cancel()
    remote.cancel()
    pending_outro = false
    generation = generation + 1
    if timer then timer:kill(); timer = nil end
    if job then mp.abort_async_command(job); job = nil end
end

-- 只在播放分集时重用 ModernZ 按钮，保留非分集播放的原始设置。
local saved
local prefix = "script-binding " .. mp.get_script_name() .. "/"
local controls = {
    show_title="yes", title=" ", show_chapter_title="no", dynamic_margins="yes",
    title_font_size="30", title_offset="29", osc_height="64", time_font_size="18",
    buttons_always_active="playlist_prev,playlist_next",
    playlist_button="yes", hide_empty_playlist_button="no", gray_empty_playlist_button="no",
    playlist_prev_mbtn_left_command=prefix.."previous",
    playlist_next_mbtn_left_command=prefix.."next-xsz",
    playlist_prev_mbtn_right_command=prefix.."intro",
    playlist_next_mbtn_right_command=prefix.."next-xsz",
    playlist_mbtn_left_command=prefix.."menu",
    playlist_mbtn_right_command=prefix.."episodes",
    title_mbtn_left_command=prefix.."menu",
}

local function toolbar(active)
    if (saved ~= nil) == active then return end
    local opts = mp.get_property_native("options/script-opts", {})
    if active then saved = {} end
    for key, value in pairs(controls) do
        local k = "modernz-" .. key
        if active then
            saved[k] = opts[k]
            opts[k] = value
        elseif opts[k] == value then
            opts[k] = saved[k]
        end
    end
    if not active then saved = nil end
    mp.set_property_native("options/script-opts", opts)
end

local function valid(name)
    return playing and title == name and mp.get_property("title") == name
end

local function request(name, action, target, callback)
    if dlna_only then
        if action ~= "auto" then mp.osd_message("请先用手机投送这一集，电脑会自动加入列表", 4) end
        return
    end
    local manual = action ~= "auto"
    if not utils.file_info(bridge) or not utils.file_info(python) or not utils.file_info(adb) then
        report("missing-tool")
        if queue.busy() then queue.finish(); return end
        if manual then mp.osd_message("找不到 ADB 或 Python，请检查插件配置") end
        return
    end
    cancel()
    pending_outro = not manual and playing and outro_done
    local id = generation
    if manual then mp.osd_message(action == "list" and "正在读取选集…" or "正在切到第 "..target.." 集…", 3) end
    report("waiting")
    timer = mp.add_timeout((manual or queue.busy()) and 0.05 or 1.5, function()
        timer = nil
        if id ~= generation or mp.get_property("title") ~= name then return end
        report("checking")
        job = mp.command_native_async({
            name="subprocess", playback_only=false, capture_stdout=true, capture_stderr=true,
            args={python, "-I", "-X", "utf8", bridge, adb, name, action, tostring(target)},
        }, function(ok, result)
            if id ~= generation then return end
            job = nil
            if mp.get_property("title") ~= name then report("changed"); return end
            local reply = ok and result.status == 0 and utils.parse_json(result.stdout)
            if not reply or not callback(reply, id) then
                pending_outro = false
                report("no-target")
                if queue.busy() then queue.finish(); return end
                if manual then mp.osd_message("未找到目标集，请检查手机连接和小柿子投屏页", 4) end
            end
        end)
    end)
end

switch = function(name, target, automatic, preparing)
    local _, current = episode(name)
    if not current then mp.osd_message("当前视频没有可识别的集数"); return end
    if target == current then return end
    if target < 1 then mp.osd_message("已经是第一集"); return end
    if automatic and not enabled then return end
    if not preparing and dlna_only and remote.select(name, target, automatic, function()
        if queue.items[target] then return queue.select(name, target, automatic) end
        return false
    end) then return end
    if not preparing and queue.select(name, target, automatic) then return end
    request(name, (automatic or preparing) and "auto" or "manual", target, function(reply, id)
        if reply.episode ~= target or type(reply.serial) ~= "string"
            or type(reply.x) ~= "number" or type(reply.y) ~= "number" then return false end
        pending_outro = false
        report("selecting")
        local tap = mp.command_native_async({
            name="subprocess", playback_only=false, capture_stdout=true, capture_stderr=true,
            args={adb, "-s", reply.serial, "shell", "input", "tap", tostring(reply.x), tostring(reply.y)},
        }, function(ok, result)
            local success = ok and result.status == 0
            if success and reply.sheet then
                -- 新一集可能已经开始播放，收起这一次打开的选集面板不依赖旧视频的生命周期。
                mp.command_native_async({
                    name="subprocess", playback_only=false, capture_stdout=true, capture_stderr=true,
                    args={python, "-I", "-X", "utf8", bridge, adb, name, "close-sheet",
                          tostring(target), reply.serial, tostring(reply.x), tostring(reply.y)},
                }, function() end)
            end
            if id ~= generation then return end
            job = nil
            report(success and "selected" or "failed")
            if not success and preparing then queue.finish(); return end
            if not success and not automatic then mp.osd_message("切集失败，请检查手机连接") end
        end)
        if not reply.sheet then job = tap end
        return true
    end)
end

queue.bind(episode, report, switch, cancel, dlna_only)
remote.bind(python, episode, report, switch)

local function adjacent(delta)
    local _, current = episode(title)
    if current then switch(title, current + delta, false) else mp.osd_message("无法识别集数") end
end

episode_list = function()
    local name = title
    local _, current = episode(name)
    if not current then mp.osd_message("请先投屏一集电视剧"); return end
    if dlna_only and remote.list(name, function() queue.list(name) end) then return end
    if queue.list(name) then return end
    request(name, "list", 0, function(reply)
        if not reply.items or #reply.items == 0 then return false end
        local items, selected = {}, 1
        for i, part in ipairs(reply.items) do
            items[i] = ("第 %02d 集"):format(part)
            if part == current then items[i] = items[i].."   正在播放"; selected = i end
        end
        report("episodes")
        mp.osd_message("", 0)
        input.select({prompt="选集   输入数字查找", items=items, default_item=selected,
            submit=function(i)
                if valid(name) and reply.items[i] then switch(name, reply.items[i], false) end
            end})
        return true
    end)
end

local function save_setting(key, value)
    local show = episode(title)
    if not show or not value or value < 0 or value > 600 then
        mp.osd_message("时长需在 0 到 600 秒之间"); return
    end
    local setting = {intro=seconds("intro"), outro=seconds("outro")}
    value = math.floor(value)
    setting[key] = value
    prefs[show] = setting
    if setting.intro == 0 and setting.outro == 0 then prefs[show] = nil end
    local f = io.open(settings_file, "w")
    local written = f and f:write(next(prefs) and utils.format_json(prefs) or "{}")
    if f then f:close() end
    local label = key == "intro" and "片头" or "片尾"
    local msg = value == 0 and "已关闭自动跳过" or "自动跳过 "..show_time(value)
    mp.osd_message(label.." · "..msg..(written and "" or "（仅本次有效）"), 3)
    report("configured")
end

local function custom_time(key)
    local name = title
    local label = key == "intro" and "片头" or "片尾"
    input.get({prompt=label.."秒数（0–600）", default_text=tostring(seconds(key)), submit=function(s)
        if valid(name) then save_setting(key, tonumber(s)) end
    end})
end

local function configure(key)
    local name = title
    local is_intro = key == "intro"
    local label = is_intro and "片头" or "片尾"
    local values = {0, 30, 60, 90, 120, 150, 180}
    local choices = {"关闭自动跳过", "30 秒", "1 分钟", "1 分 30 秒", "2 分钟", "2 分 30 秒", "3 分钟"}
    local mark = is_intro and position or (duration and position and duration - position)
    if mark and mark > 0 and mark <= 600 then
        values[#values+1] = math.floor(mark + 0.5)
        choices[#choices+1] = "用当前画面标记"..(is_intro and "正片开始" or "片尾开始").."  "..show_time(values[#values])
    end
    choices[#choices+1] = "自定义秒数…"
    report("configure-"..key)
    input.select({prompt="本剧"..label.."时长", items=choices, submit=function(i)
        if not valid(name) then return end
        if values[i] then save_setting(key, values[i]); return end
        custom_time(key)
    end})
end

local function skip_intro(automatic)
    if not playing or not duration or not position then return end
    local target = seconds("intro")
    if target == 0 and not automatic then target = 90 end
    if target <= position or target >= duration - 10 then
        if not automatic then mp.osd_message("已过片头或视频太短") end
        return
    end
    intro_done = true
    mp.commandv("seek", target, "absolute+exact")
    mp.osd_message("已跳到 "..show_time(target))
end

local function toggle()
    if queue.busy() then queue.finish(); return end
    enabled = not enabled
    cancel()
    report(enabled and "enabled" or "disabled")
    mp.osd_message("小柿子自动连播  "..(enabled and "已开启" or "已关闭"))
end

menu = function()
    if queue.busy() then queue.finish(); return end
    if dlna_only and playing and panel.toggle() then
        report(panel.open and "menu" or "playing")
        return
    end
    local name = title
    local show, current = episode(name)
    if not current then mp.osd_message("请先投屏带集数的电视剧"); return end
    local intro, outro = seconds("intro"), seconds("outro")
    report("menu")
    local list_label = dlna_only and ("选集    已收到 "..queue.count.." 集") or "选集…"
    local total = remote.total(name)
    if total then list_label = "选集    小柿子共 "..total.." 集" end
    local queue_label = dlna_only and "清空已投列表" or
                        "息屏连播    "..(queue.show and ("已排 "..queue.count.." 集") or "提前排集…")
    input.select({
        prompt=show.."  ·  第 "..current.." 集",
        items={list_label, "上一集", "下一集", "跳过片头   跳至 "..show_time(intro > 0 and intro or 90),
               "跳过片尾   播放下一集", "自动跳过片头    "..(intro > 0 and show_time(intro) or "关"),
               "自动跳过片尾    "..(outro > 0 and show_time(outro) or "关"),
               "自动连播    "..(enabled and "开" or "关"),
               dlna_only and (remote.ip and "手机选集    连接设置" or "连接小柿子模块…") or queue_label,
               dlna_only and queue_label or nil},
        submit=function(i)
            if not valid(name) then return end
            local actions = {episode_list, function() adjacent(-1) end, function() adjacent(1) end,
                function() skip_intro(false) end, function() adjacent(1) end, function() configure("intro") end,
                function() configure("outro") end, toggle,
                function() if dlna_only then remote.config(name) else queue.menu(name) end end,
                function() queue.menu(name) end}
            if actions[i] then actions[i]() end
        end})
end

local function shortcut()
    if not title or not position or not duration then return end
    local target = seconds("intro")
    if target == 0 then target = 90 end
    if duration > target + 10 and position < target then return "skip" end
    local _, n = episode(title)
    local total = remote.total(title)
    if duration - position <= math.max(seconds("outro"), math.min(duration * .1, 180))
        and ((total and n < total) or (not total and (remote.ip or queue.items[n+1]))) then
        return "skipEnd"
    end
end

panel = dofile(utils.join_path(dir, "panel.lua"))
panel.bind(function()
    if not playing then return end
    local show, current = episode(title)
    return {show=show, current=current, total=remote.total(title), ip=remote.ip~=nil,
        items=queue.items, count=queue.count, intro=seconds("intro"), outro=seconds("outro"),
        enabled=enabled, position=position or 0, duration=duration or 0, quick=shortcut()}
end, function(action, a, b)
    if not title or not valid(title) then return end
    if action == "refresh" then remote.refresh(title)
    elseif action == "select" then switch(title, a, false)
    elseif action == "auto" then toggle()
    elseif action == "save" then save_setting(a,b)
    elseif action == "device" then remote.config(title)
    elseif action == "clear" then queue.menu(title)
    elseif action == "skip" then skip_intro(false)
    elseif action == "skipEnd" then adjacent(1)
    elseif action == "custom" then custom_time(a) end
end, speed)

local function reset()
    cancel()
    playing, title, position, duration = false, nil, nil, nil
    panel.reset()
    intro_done, outro_done = false, false
    toolbar(false)
    report("idle")
end

local function update_title(name)
    if not playing or name == title then return end
    if title then
        panel.reset()
        cancel()
        intro_done, outro_done = false, false
        title = nil
    end
    if not episode(name) then
        toolbar(false)
        report("idle")
        return
    end
    if queue.show and episode(name) ~= queue.show then queue.clear(true) end
    title = name
    queue.observe(name, not remote.ip)
    if dlna_only then remote.observe(name) end
    toolbar(true)
    report("playing")
end

local function loaded()
    cancel()
    queue.loaded()
    playing = true
    position = mp.get_property_number("time-pos")
    duration = mp.get_property_number("duration")
    update_title(mp.get_property("title"))
end

speed.bind(function(key,event)
    if panel and panel.open then panel.key(key,event); return true end
    return false
end, function() if panel then panel.refresh() end end)

mp.register_event("start-file", reset)
mp.register_event("file-loaded", loaded)
mp.register_event("shutdown", cancel)
mp.register_script_message("set-hancast-title", cancel)
mp.observe_property("title", "string", function(_, value) update_title(value) end)
mp.observe_property("duration", "number", function(_, value)
    if playing and value and value > 0 then duration = value; panel.refresh() end
end)
mp.observe_property("time-pos", "number", function(_, value)
    if queue.busy() or not playing or not value then return end
    local previous, old = position, shortcut()
    position = value
    if old ~= shortcut() or (panel.open and math.floor(previous or 0) ~= math.floor(value)) then
        panel.refresh()
    end
    if not title or not duration or mp.get_property("title") ~= title then return end
    if pending_outro and value < duration - seconds("outro") then
        cancel()
        outro_done = false
        report("playing")
    end
    if value <= 0 then return end
    if not intro_done then
        intro_done = true
        if value < 5 then skip_intro(true) end
    end
    local outro = seconds("outro")
    if enabled and not outro_done and outro > 0 and duration > outro + seconds("intro") + 10
        and value >= duration - outro and not mp.get_property_native("pause") then
        outro_done = true
        local _, part = episode(title)
        switch(title, part + 1, true)
    end
end)
mp.observe_property("pause", "bool", function(_, paused)
    if playing and paused and pending_outro then
        cancel()
        outro_done = false
        report("playing")
    end
end)
mp.register_event("end-file", function(event)
    queue.ended(event.reason)
    local name = title
    local _, current = episode(name)
    local finished = current and event.reason == "eof" and duration and position
        and duration > 0 and position > 0 and math.abs(duration - position) <= 3
    -- 片尾设置接近零时，沿用同一集还在执行中的选集请求。
    if finished and outro_done and (not dlna_only or remote.ip) then
        playing = false
        panel.reset()
        toolbar(false)
        return
    end
    reset()
    if finished then switch(name, current + 1, true) end
end)

mp.add_key_binding("F7", "menu", menu)
mp.add_key_binding("F8", "toggle-xsz", toggle)
mp.add_key_binding("Shift+F7", "previous", function() adjacent(-1) end)
mp.add_key_binding("Shift+F8", "next-xsz", function() adjacent(1) end)
mp.add_key_binding(nil, "episodes", episode_list)
mp.add_key_binding(nil, "intro", function() skip_intro(false) end)
if mp.get_property_number("time-pos") then loaded() else report("idle") end
