-- 只在用户开启时记录本次投屏收到的剧集。链接仅存在当前播放器的内存中。
local mp = require "mp"
local input = require "mp.input"
local q = {items={}, count=0}
local episode, report, switch, cancel, dlna_only
local observed_path
local batch, incoming, visit, sequence = nil, nil, 0, 0

function q.bind(parse, notify, change, stop, pure)
    dlna_only = pure
    episode, report, switch, cancel = parse, notify, change, stop
end

function q.busy()
    return batch ~= nil
end

function q.clear(keep_observation)
    if not keep_observation then observed_path = nil end
    cancel()
    batch, incoming = nil, nil
    q.show, q.items, q.count = nil, {}, 0
    visit = visit + 1
end

local function add(name)
    local show, part = episode(name)
    local path = mp.get_property("path", "")
    if not show or show ~= q.show or not path:match("^https?://") then return false end
    if not mp.get_property_number("duration") or mp.get_property("title") ~= name then return false end
    for n, item in pairs(q.items) do
        if n ~= part and item.path == path then return false end
    end
    if not q.items[part] then q.count = q.count + 1 end
    q.items[part] = {name=name, path=path}
    return true
end

-- 仅在收到新文件时收录一次。等待 HanCast 标题更新，避免把旧集号和新地址对应起来。
function q.observe(name, notify)
    if not dlna_only or not observed_path then return end
    local path, here = observed_path, visit
    mp.add_timeout(0.75, function()
        if here ~= visit or path ~= observed_path or path ~= mp.get_property("path")
           or mp.get_property("title") ~= name then return end
        local show = episode(name)
        if not show then return end
        observed_path = nil
        if show ~= q.show then q.items, q.count, q.show = {}, 0, show end
        if not add(name) then
            report("queue-unavailable")
            mp.osd_message("本集没有可单独播放的地址，请在手机选集", 4)
            return
        end
        report("queue-ready")
        if notify then mp.osd_message(("本次已投 %d 集"):format(q.count), 2) end
    end)
end

local function play(item, pos, paused, message)
    cancel()
    incoming = {item=item, pos=pos or 0, paused=paused or false, message=message}
    -- 更新 HanCast 原有的标题脚本，使窗口、控制条和跳过设置都指向新一集。
    mp.commandv("script-message", "set-hancast-title", item.name)
    mp.commandv("loadfile", item.path, "replace")
end

function q.select(name, target, automatic)
    if not q.show or episode(name) ~= q.show then return false end
    if batch or incoming then
        if not automatic then mp.osd_message("正在排集或切换，请稍候") end
    elseif q.items[target] then
        play(q.items[target])
    else
        mp.osd_message(("第 %d 集未排入，请亮屏投送这一集"):format(target), 4)
    end
    return true
end

function q.list(name)
    if not q.show or episode(name) ~= q.show or q.count == 0 then return false end
    local _, current = episode(name)
    local nums, labels, index = {}, {}, 1
    for n in pairs(q.items) do nums[#nums+1] = n end
    table.sort(nums)
    for i, n in ipairs(nums) do
        labels[i] = ("第 %02d 集"):format(n)
        if n == current then index=i; labels[i]=labels[i].."   正在播放" end
    end
    input.select({prompt="电脑已排集  ·  无需手机操作", items=labels, default_item=index,
        submit=function(i)
            if nums[i] and nums[i] ~= current and mp.get_property("title") == name then
                q.select(name, nums[i], false)
            end
        end})
    return true
end

function q.finish()
    if not batch then return end
    local root = batch
    batch = nil
    cancel()
    local msg = ("已排好 %d 集，可拔线息屏。按 F7 选集"):format(q.count)
    if q.count == 1 then
        q.clear()
        msg = "没收到后续集，请检查小柿子投屏页和连接，或手动排集"
    end
    if root.item.path ~= mp.get_property("path") then
        play(root.item, root.pos, root.paused, msg)
    else
        mp.set_property_native("pause", root.paused)
        mp.osd_message(msg, 5)
    end
    report("queue-ready")
end

local function advance(name)
    local _, n = episode(name)
    if not batch or not n then return end
    if n >= batch.last then q.finish(); return end
    batch.expected = n + 1
    sequence = sequence + 1
    local id = sequence
    mp.osd_message(("提前排集  ·  正在接收第 %d 集，请保持手机亮屏"):format(n + 1), 8)
    switch(name, n + 1, false, true)
    mp.add_timeout(22, function()
        if batch and sequence == id then q.finish() end
    end)
end

local function start(name, amount)
    if mp.get_property("title") ~= name or batch or incoming then return end
    q.clear()
    local show, part = episode(name)
    q.show = show
    if not add(name) then
        q.clear()
        mp.osd_message("此视频暂不支持提前排集，请等起播后重试")
        return
    end
    if amount == 0 then
        report("queue-manual")
        mp.osd_message("请用手机依次投送每一集，看到已排集提示后再切。按 F7 选集", 6)
        return
    end
    batch = {item=q.items[part], last=part + amount, pos=mp.get_property_number("time-pos", 0),
             paused=mp.get_property_native("pause")}
    mp.set_property_native("pause", true)
    advance(name)
end

function q.menu(name)
    if dlna_only then
        input.select({prompt="清空这部剧已投送的集数？", items={"保留列表", "清空列表"},
            submit=function(i)
                if i == 2 and mp.get_property("title") == name then
                    q.clear()
                    report("playing")
                    mp.osd_message("已清空，继续投屏可重新添加")
                end
            end})
        return
    end
    if batch then q.finish(); return end
    if q.show then
        input.select({prompt=("本次已排 %d 集"):format(q.count),
            items={"从已排集数中选择", "清空队列，恢复手机切集"},
            submit=function(i)
                if mp.get_property("title") ~= name then return end
                if i == 1 then q.list(name)
                elseif i == 2 then
                    q.clear()
                    report("playing")
                    mp.osd_message("排集已清空。如需同步，请用手机重新投屏", 4)
                end
            end})
        return
    end
    report("queue-menu")
    input.select({prompt="息屏连播  ·  排好前请保持手机亮屏",
        items={"预排后 3 集，完成后回到本集", "预排后 6 集，完成后回到本集", "手动排集  ·  无需数据线"},
        submit=function(i)
            if i then start(name, ({3,6,0})[i]) end
        end})
end

function q.loaded()
    visit = visit + 1
    observed_path = nil
    if not dlna_only and not q.show and not incoming then return end
    local here, path = visit, mp.get_property("path", "")
    if incoming then
        local restore = incoming
        incoming = nil
        if restore.item.path == path then
            mp.set_property("force-media-title", restore.item.name)
            mp.set_property("title", restore.item.name)
            mp.set_property_native("pause", restore.paused)
            if restore.pos > 0 then mp.commandv("seek", restore.pos, "absolute+exact") end
            if restore.message then mp.osd_message(restore.message, 6) end
            return
        end
    end
    if dlna_only then
        if path:match("^https?://") then observed_path = path end
        return
    end
    if batch then mp.set_property_native("pause", true) end
    -- 等待手机更新标题和播放状态，避免把旧集号与新地址配对。
    mp.add_timeout(0.85, function()
        if here ~= visit or not q.show or path ~= mp.get_property("path") then return end
        local name = mp.get_property("title")
        local show, n = episode(name)
        if show ~= q.show or (batch and batch.expected ~= n) then
            q.clear()
            report("queue-changed")
            return
        end
        if not add(name) then
            if batch then q.finish() else mp.osd_message("未排入，请重新投屏这一集") end
            return
        end
        if batch then
            mp.set_property_native("pause", true)
            advance(name)
        else
            report("queue-ready")
            mp.osd_message(("已排入第 %d 集，共 %d 集。F7 可选集"):format(n,q.count), 4)
        end
    end)
end

function q.ended(reason)
    observed_path = nil
    visit = visit + 1
    if not q.show and not incoming then return end
    if reason == "error" then
        if batch then q.finish(); return end
        incoming = nil
        mp.osd_message("播放失败，地址可能过期，请用手机重新投屏", 5)
    elseif reason == "stop" and not incoming and not dlna_only then
        local here = visit
        mp.add_timeout(1, function()
            if here == visit and mp.get_property_native("idle-active") then
                q.clear()
                report("idle")
            end
        end)
    end
end
return q
