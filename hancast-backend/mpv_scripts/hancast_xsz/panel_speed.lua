-- 点按左键后退、右键快进。长按左键倍速快退、右键倍速快进。
local mp = require "mp"
local utils = require "mp.utils"
local file = utils.join_path(mp.get_script_directory(), "hold-speed.txt")
local speed = {choices={1.25, 1.5, 1.75, 2, 2.5, 3, 4}, rate=2}
local down, notify = {}, nil
local seekBy = {LEFT=-5, RIGHT=5}
local holdDelay = 0.30
local timer, tapDeadline
local holdInterval = 0.12

local function supported(value)
    for _, n in ipairs(speed.choices) do if value == n then return true end end
end

local conf = io.open(file,"r")
if conf then
    local n = tonumber(conf:read("*l"))
    conf:close()
    if supported(n) then speed.rate = n end
end

function speed.set(value)
    if not supported(value) then return end
    speed.rate = value
    local f = io.open(file,"w")
    local saved = f and f:write(tostring(value))
    if f then f:close() end
    if not saved then mp.osd_message("倍速未能保存，仅本次生效") end
    notify()
end

function speed.release()
    down = {}
    tapDeadline = nil
    if timer then timer:kill(); timer = nil end
    speed.active, speed.direction = nil,nil
    notify()
end

local function seek(key, multiplier)
    if mp.get_property_native("idle-active") then return end
    mp.commandv("seek", seekBy[key] * (multiplier or 1), "relative+exact")
end

local function accelerate(key)
    timer, tapDeadline = nil, nil
    if not down[key] or mp.get_property_native("idle-active") then return end
    -- MPV 不支持负数 speed。长按改为按倍率重复跳转，左键向后、右键向前，
    -- 松开立即停止，行为和常见播放器的临时快退/快进一致。
    speed.active, speed.direction = speed.rate, key
    seek(key, speed.rate)
    timer = mp.add_periodic_timer(holdInterval, function()
        if down[key] and not mp.get_property_native("idle-active") then
            seek(key, speed.rate)
        else
            speed.release()
        end
    end)
    notify()
end

function speed.bind(navigate, changed)
    notify = changed
    local function handle(key, e)
        if e.canceled then speed.release(); return end
        if e.event == "up" then
            if not down[key] then return end
            down[key] = nil
            if next(down) then return end
            -- 计时器可能因播放器忙碌而延迟，松键时仍要核对实际按住的时长。
            local tapped = tapDeadline and mp.get_time() < tapDeadline
            speed.release()
            if tapped then seek(key) end
            return
        end
        if navigate(key,e.event) then return end
        if e.event == "press" then
            -- IPC 的 keypress 是一次完整点按，不再等待 up。
            if not next(down) then seek(key) end
            return
        end
        if e.event ~= "down" or down[key] then return end
        if mp.get_property_native("idle-active") then return end
        if next(down) then
            -- 同时按住两键只保留一次长按，最后一键松开时恢复。
            down[key], tapDeadline = true, nil
            return
        end
        down[key] = true
        tapDeadline = mp.get_time() + holdDelay
        timer = mp.add_timeout(holdDelay, function() accelerate(key) end)
    end
    for _, key in ipairs({"LEFT","RIGHT"}) do
        mp.add_forced_key_binding(key, "hold-"..key, function(e) handle(key,e) end,
            {complex=true, repeatable=true})
    end
    mp.observe_property("focused","bool",function(_,focused)
        if focused == false then speed.release() end
    end)
    mp.observe_property("pause","bool",function(_,paused)
        if paused then speed.release() end
    end)
    mp.register_event("start-file",speed.release)
    mp.register_event("end-file",speed.release)
    mp.register_event("shutdown",speed.release)
end
return speed
