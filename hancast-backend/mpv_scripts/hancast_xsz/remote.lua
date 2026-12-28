-- 配套手机端实现 UPnP AVTransport 的集数查询和按轨号选集。
local mp, input, utils = require "mp", require "mp.input", require "mp.utils"
local dir = mp.get_script_directory()
local file = utils.join_path(dir, "phone-ip.txt")
local controller = utils.join_path(dir, "controller.py")
local r = {}
local python, episode, report, select_target
local show, pending, generation = nil, nil, 0
local checked = -math.huge
local f = io.open(file, "r")
if f then r.ip = f:read("*l"); f:close() end

local function save(ip)
    local conf = io.open(file, "w")
    if conf then conf:write(ip or ""); conf:close() end
    r.ip = ip
end

function r.bind(exe, parse, notify, select)
    python, episode, report, select_target = exe, parse, notify, select
end

function r.cancel()
    generation = generation + 1
    if pending then mp.abort_async_command(pending); pending = nil end
end

function r.total(name)
    local series, n = episode(name)
    if r.ip and show and show == series and r.count and r.count >= n then return r.count end
end

local function request(ip, name, target, callback)
    local series = episode(name)
    if not series or not ip then return end
    r.cancel()
    local id = generation
    if not utils.file_info(python) or not utils.file_info(controller) then
        mp.osd_message("未找到 Python 或手机连接组件")
        return
    end
    pending = mp.command_native_async({
        name="subprocess", playback_only=false, capture_stdout=true, capture_stderr=true,
        args={python, "-I", "-X", "utf8", controller, ip, series, tostring(target)}
    }, function(ok,result)
        if id ~= generation then return end
        pending = nil
        local item = ok and result.status==0 and utils.parse_json(result.stdout)
        callback(item or {})
    end)
end

local function explain(item)
    if item.screen == false then
        mp.osd_message("请亮屏停在小柿子投屏页，确认剧名和集数", 5)
    else
        mp.osd_message("请检查手机选集服务、两端地址和 Wi-Fi", 5)
    end
end

local function read(ip,name,manual,callback)
    local series,n = episode(name)
    request(ip,name,0,function(reply)
        if mp.get_property("title") ~= name then return end
        checked = mp.get_time()
        if reply.count and reply.count >= n and reply.count <= 1000 then
            if ip ~= r.ip then save(ip) end
            show, r.count = series, reply.count
            report("phone-ready")
            if manual then mp.osd_message("手机已连接 · 可选 "..r.count.." 集，按 F7 选集", 4) end
            if callback then callback(true) end
        else
            r.count = nil
            report("phone-unavailable")
            if manual then explain(reply) end
            if callback then callback(false) end
        end
    end)
end

-- 投屏页有时晚于视频就绪。一次延迟重试，切集、断开或重新操作时旧请求失效。
local function discover(name, retry)
    if not r.ip or pending or mp.get_property("title") ~= name then return end
    read(r.ip, name, false, function(ok)
        if ok or not retry then return end
        local id = generation
        mp.add_timeout(2.5, function()
            if id == generation then discover(name, false) end
        end)
    end)
end

function r.observe(name)
    if show ~= episode(name) then r.count=nil end
    if not r.ip then return end
    local id = generation
    mp.add_timeout(1.4, function()
        if id == generation then discover(name, true) end
    end)
end

-- 仅在选集面板可见时刷新，避免后台轮询和中断正在进行的切集。
function r.refresh(name)
    if not r.ip or pending then return end
    if mp.get_time() - checked >= (r.total(name) and 12 or 3) then discover(name, true) end
end

function r.select(name,target,automatic,fallback)
    if not r.ip then return false end
    if not automatic then mp.osd_message("请求第 "..target.." 集…", 3) end
    request(r.ip,name,target,function(reply)
        if reply.selected == target then
            report("phone-selected")
        else
            local last = r.total(name) and target > r.count
            if not last then r.count=nil end
            report("phone-unavailable")
            if not fallback() then
                if last then mp.osd_message("已到更新的最后一集")
                else explain(reply) end
            end
        end
    end)
    return true
end

function r.list(name, fallback)
    if not r.ip then return false end
    local function display()
        local count = r.total(name)
        local _, current = episode(name)
        if not count or not current then fallback(); return end
        local labels={}
        for n=1,count do
            labels[n]=("第 %02d 集"):format(n)..(n==current and "   正在播放" or "")
        end
        input.select({prompt="小柿子    共 "..count.." 集",items=labels,default_item=current,
            submit=function(n)
                if n and mp.get_property("title")==name and n~=current then select_target(name,n,false) end
            end})
    end
    if r.total(name) then display() else read(r.ip,name,true,display) end
    return true
end

function r.config(name)
    local function configure()
        input.get({prompt="手机 Wi-Fi IPv4 地址",default_text=r.ip or "",submit=function(ip)
            if mp.get_property("title")~=name or not ip then return end
            if not ip:match("^%d+%.%d+%.%d+%.%d+$") then mp.osd_message("请输入手机 IPv4 地址");return end
            mp.osd_message("正在核对小柿子投屏页…")
            read(ip,name,true)
        end})
    end
    if not r.ip then configure();return end
    input.select({prompt="手机选集", items={"重新读取剧集","更改手机地址","断开，恢复普通 DLNA"},
        submit=function(i)
            if mp.get_property("title")~=name then return end
            if i==1 then read(r.ip,name,true)
            elseif i==2 then configure()
            elseif i==3 then r.cancel();save(nil);show=nil;r.count=nil;report("playing")
                mp.osd_message("已断开手机选集，请在手机上关闭本次连接") end
        end})
end
return r
