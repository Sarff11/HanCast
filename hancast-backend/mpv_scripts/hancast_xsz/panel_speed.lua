-- 点按左键快进、右键后退。长按任一方向键临时加速，不附带跳转。
local mp = require "mp"
local utils = require "mp.utils"
local file = utils.join_path(mp.get_script_directory(), "hold-speed.txt")
local speed = {choices={1.25, 1.5, 1.75, 2, 2.5, 3, 4}, rate=2}
local down, original, applied, notify = {}, nil, nil, nil
local seekBy = {LEFT=5, RIGHT=-5}
local holdDelay = 0.30
local timer, tapDeadline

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
    if not original then return end
    local current = mp.get_property_number("speed",1)
    if math.abs(current - applied) < 0.0001 then
        mp.set_property_number("speed",original)
    end
    original, applied, speed.active = nil,nil,nil
    notify()
end

local function seek(key)
    if mp.get_property_native("idle-active") then return end
    mp.commandv("seek", seekBy[key], "relative+exact")
end

local function accelerate()
    timer, tapDeadline = nil, nil
    if not next(down) or mp.get_property_native("idle-active") then return end
    original = mp.get_property_number("speed",1)
    applied = math.max(original, speed.rate)
    mp.set_property_number("speed",applied)
    speed.active = applied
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
        timer = mp.add_timeout(holdDelay, accelerate)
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
