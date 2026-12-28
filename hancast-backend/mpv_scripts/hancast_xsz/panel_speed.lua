-- 方向键按住期间使用目标倍速，松开后恢复原有播放速度。
local mp = require "mp"
local utils = require "mp.utils"
local file = utils.join_path(mp.get_script_directory(), "hold-speed.txt")
local speed = {choices={1.25, 1.5, 1.75, 2, 2.5, 3, 4}, rate=2}
local down, original, applied, notify = {}, nil, nil, nil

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
    if not original then return end
    local current = mp.get_property_number("speed",1)
    if math.abs(current - applied) < 0.0001 then
        mp.set_property_number("speed",original)
    end
    original, applied, speed.active = nil,nil,nil
    notify()
end

function speed.bind(navigate, changed)
    notify = changed
    local function handle(key, e)
        if e.canceled or e.event == "up" then
            down[key] = nil
            if not next(down) then speed.release() end
            return
        end
        if navigate(key,e.event) or e.event ~= "down" then return end
        if mp.get_property_native("idle-active") then return end
        down[key] = true
        if original then return end
        original = mp.get_property_number("speed",1)
        applied = math.max(original, speed.rate)
        mp.set_property_number("speed",applied)
        speed.active = applied
        notify()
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
    mp.register_event("end-file",speed.release)
    mp.register_event("shutdown",speed.release)
end
return speed
