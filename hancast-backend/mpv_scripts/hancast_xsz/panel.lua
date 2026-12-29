-- 分集播放控件。所有坐标都使用同一套 OSD 逻辑尺寸。
local mp,utils = require "mp",require "mp.utils"
local draw=dofile(utils.join_path(mp.get_script_directory(),"panel_draw.lua"))
local ui={open=false}
local overlay=mp.create_osd_overlay("ass-events")
overlay.z=1700
local model,command,rate
local page,first,focus,typed="closed",1,nil,""
local buttons,order={},{}
local hover,mouseArea,lastData,lastState
local redraw,change,activate,bindPointer
local size,cols,rows,slots=1,5,2,10
local visible,available={},0
local refreshTimer
local gold,white,ink,muted="FF974B","F6F8FB","191B21","A7ADB9"
local edge,tile,hot,disabled="343740","2A2D35","40444E","727780"
local paths={
    close="m 0 1 l 1 0 7 6 13 0 14 1 8 7 14 13 13 14 7 8 1 14 0 13 6 7",
    right="m 1 0 l 8 7 1 14 0 12 5 7 0 2",
    left="m 7 0 l 0 7 7 14 8 12 3 7 8 2",
    next="m 0 0 l 11 7 0 14 m 12 0 l 14 0 14 14 12 14",
    prev="m 0 0 l 2 0 2 14 0 14 m 14 0 l 3 7 14 14",
    fast="m 0 0 l 8 6 0 12 m 9 0 l 17 6 9 12",
}
local function contains(id,x,y)
    local b=buttons[id]
    return b and x>=b.x and x<b.x+b.w and y>=b.y and y<b.y+b.h
end
local function add(id,x,y,w,h,action,tabstop)
    buttons[id]={x=x,y=y,w=w,h=h,action=action}
    if tabstop then order[#order+1]=id end
    return (hover or focus)==id
end
local function selected(n) return "ep"..n end
local function record(current)
    local val=page..":"..tostring(hover)..":"..tostring(focus)..":"..first..":"..current..":"..
        rate.rate..":"..available..":"..table.concat(visible,",")
    if lastState~=val then
        lastState=val
        mp.set_property_native("user-data/hancast-menu",{page=page,hover=hover or "",focus=focus or "",
            first=first,current=current,rate=rate.rate,visible=visible,available=available})
    end
end
local function numbers(m)
    local list={}
    if m.total then
        for i=1,m.total do list[i]=i end
    else
        for n in pairs(m.items) do list[#list+1]=n end
        if m.current and not m.items[m.current] then list[#list+1]=m.current end
        table.sort(list)
    end
    return list
end
local function find(list,n)
    for i,v in ipairs(list) do if v==n then return i end end
end

local function bars(d,x,y,c)
    for i,h in ipairs({8,15,11}) do d.rect(x+(i-1)*5,y-h/2,3,h,1,c) end
end

-- ModernZ 默认布局的标题行 30+29，播放控制行 64。用实际边距换算缩放，
-- 让按钮和命中区都与播放键同高。右侧为投屏时才出现的下载键预留位置。
local function picker(d,W,H,u)
    local width=W/u
    local y=H-32*u
    local wide=width>=1150
    local x=wide and math.max(W/2+195*u,W-374*u) or W/2+162*u
    if width<550 then x=37*u end -- 竖屏时原生列表键已隐藏
    local w,h=(wide and 94 or 48)*u,44*u
    local active=add("picker",x-w/2,y-h/2,w,h,"toggle",false)
    local c=(ui.open or active) and gold or white
    if wide then
        for i=0,3 do
            d.rect(x+(-33+i%2*10)*u,y+(-9+math.floor(i/2)*10)*u,8*u,8*u,2*u,c)
        end
    end
    d.text(x+(wide and 13*u or 0),y,(wide and 22 or 20)*u,"选集",c,true,5)
end

local function bar(d,m,W,H,bottom)
    if not m.current or bottom<=0 then return end
    local u=bottom/(30+29+64)
    picker(d,W,H,u)
    local y=math.floor(H-bottom*0.79)
    -- 竖屏时 ModernZ 会把播放时间移到标题行右端，不能被片头按钮遮住。
    local r=W-22
    if W/u<850 then r=r-158*u end
    if m.quick and r>=420 and not ui.open then
        local over=add("quick",r-121,y-19,121,38,m.quick,false)
        d.rect(r-121,y-19,121,38,19,over and "402D22" or "0F1219",25)
        d.text(r-105,y,17,m.quick=="skip" and "跳过片头" or "跳过片尾",over and gold or white,true)
        d.path(r-35,y-6,over and gold or white,paths.fast)
        r=r-132
    end
    local name=draw.truncate(m.show,math.max(2,(r-166)/22))
    local num=string.format("第 %02d 集",m.current)
    d.rect(22,y-14,4,28,2,gold)
    d.text(38,y,24,name,white,true)
    local w=0
    for ch in name:gmatch("[%z\1-\127\194-\244][\128-\191]*") do w=w+(#ch>1 and 20 or 12) end
    d.text(50+w,y+1,18,num,"D9DDE4")
    add("title",16,y-20,math.min(145+w,r-24),40,"toggle",false)
end

local function episodeGrid(d,m,x,y,w,list)
    local last=math.min(first+slots-1,#list)
    local label=m.total and ("共 "..m.total.." 集") or ("已投 "..#list.." 集")
    bars(d,x,y+1,gold)
    d.text(x+22,y,17,"第 "..m.current.." 集",white,true)
    d.text(x+106,y,15,label,muted)
    if #list>slots then
        local function arrow(id,pos,ok,path)
            local over=ok and add(id,pos-15,y-15,30,30,id,false)
            if over then d.rect(pos-15,y-15,30,30,8,hot) end
            d.path(pos-4,y-7,ok and (over and gold or white) or disabled,paths[path])
        end
        arrow("backPage",x+w-110,first>1,"left")
        d.text(x+w-62,y,15,first.."–"..last,white,false,5)
        arrow("forwardPage",x+w-13,last<#list,"right")
    end
    local gap=8
    local cell=(w+gap)/cols-gap
    y=y+27
    for i=first,last do
        local n=list[i]
        visible[#visible+1]=n
        local bx=x+((i-first)%cols)*(cell+gap)
        local by=y+math.floor((i-first)/cols)*49
        local over=add(selected(n),bx,by,cell,41,n,true)
        local active=n==m.current
        if active then
            d.rect(bx,by,cell,41,10,gold)
            d.rect(bx+1,by+1,cell-2,39,9,"493023")
        else d.rect(bx,by,cell,41,10,over and hot or tile) end
        d.text(bx+cell/2,by+20.5,n>999 and 16 or 19,string.format("%02d",n),
            (active or over) and gold or white,true,5)
    end
    y=y+math.ceil((last-first+1)/cols)*49+7
    local box=(w-10)/2
    for i,key in ipairs({"prev","next"}) do
        local left=i==1
        local bx=x+(i-1)*(box+10)
        local target=m.current+(left and -1 or 1)
        local ok=target>0 and (m.total and target<=m.total or not m.total and (m.ip or m.items[target]))
        local over=ok and add(key,bx,y,box,38,target,true)
        local c=ok and (over and gold or white) or disabled
        d.rect(bx,y,box,38,10,over and hot or "252831")
        d.path(bx+box/2+(left and -41 or 27),y+12,c,paths[key])
        d.text(bx+box/2+(left and 10 or -10),y+19,17,left and "上一集" or "下一集",c,false,5)
    end
    return y+52
end

local function switchRow(d,m,x,y,w)
    d.rect(x,y,w,1,0,edge)
    local over=add("auto",x,y,w,54,"auto",true)
    d.text(x,y+27,17,"自动连播",over and gold or white)
    local dot=m.total and "69D8A3" or muted
    d.rect(x+102,y+24,7,7,3,dot)
    d.text(x+116,y+27,15,m.total and "手机已连接" or (m.ip and "等待手机" or "本次投屏"),muted)
    d.rect(x+w-44,y+15,44,24,12,m.enabled and "FF893A" or "535967")
    d.rect(x+w-(m.enabled and 21 or 41),y+18,18,18,9,"FFFFFF")
end

local function timeLabel(s)
    return s>0 and string.format("%d:%02d",math.floor(s/60),s%60) or "关闭"
end

local function settings(d,m,x,y,w)
    local function row(id,name,value)
        local active=add(id,x-8,y,w+16,46,id,true)
        if active then d.rect(x-8,y+2,w+16,42,9,tile) end
        d.text(x,y+23,17,name,white)
        d.text(x+w-22,y+23,16,value,(active or id=="speed") and gold or muted,false,6)
        d.path(x+w-9,y+16,active and white or muted,paths.right)
        y=y+46
    end
    row("speed","长按倍速",rate.rate.."×")
    row("intro","自动跳过片头",timeLabel(m.intro))
    row("outro","自动跳过片尾",timeLabel(m.outro))
    d.rect(x,y+5,w,1,0,edge)
    y=y+11
    row("device","手机选集",m.total and "已连接" or (m.ip and "重新连接" or "连接手机"))
    row("clear","清空已投列表",m.count.." 集")
    y=y+8
    for i,label in ipairs({"跳过片头","跳过片尾"}) do
        local bx=x+(i-1)*(w+10)/2
        local id=i==1 and "skip" or "skipEnd"
        local over=add(id,bx,y,(w-10)/2,38,id,true)
        d.rect(bx,y,(w-10)/2,38,9,over and hot or tile)
        d.text(bx+(w-10)/4,y+19,17,label,over and gold or white,false,5)
    end
end

local function choices(d,m,x,y,w)
    local accel=page=="speed"
    local label=accel and "长按倍速" or (page=="intro" and "自动跳过片头" or "自动跳过片尾")
    local over=add("return",x-6,y-16,w-34,32,m.current and "settings" or "close",false)
    d.path(x,y-7,over and gold or white,paths.left)
    d.text(x+21,y,20,label,white,true)
    local hint=accel and "点按 ← 后退 5 秒，→ 快进 5 秒" or
        (page=="intro" and "按本剧保存，从头播放时生效" or "按剩余时长切到下一集，需开启自动连播")
    d.text(x,y+34,16,hint,muted)
    if accel then
        d.text(x,y+58,16,"长按 ← 倍速快退，长按 → 倍速快进，松开停止",muted)
        y=y+24
    end
    local values=accel and rate.choices or {0,30,60,90,120,150,180}
    local selectedValue=accel and rate.rate or m[page]
    local cell=(w-24)/4
    y=y+65
    for i,n in ipairs(values) do
        local bx=x+(i-1)%4*(cell+8)
        local by=y+math.floor((i-1)/4)*54
        local hotkey=add("value"..i,bx,by,cell,44,{value=n},true)
        local current=n==selectedValue
        d.rect(bx,by,cell,44,9,current and gold or (hotkey and hot or tile))
        d.text(bx+cell/2,by+22,17,accel and (n.."×") or timeLabel(n),current and ink or white,true,5)
    end
    if not accel then
        local bx=x+3*(cell+8)
        local active=add("custom",bx,y+54,cell,44,"custom",true)
        d.rect(bx,y+54,cell,44,9,active and hot or tile)
        d.text(bx+cell/2,y+76,16,"自定义",active and gold or white,false,5)
        local sec=page=="intro" and m.position or m.duration-m.position
        sec=math.floor(sec+.5)
        if sec>0 and sec<=600 and m.duration>0 then
            local activeMark=add("mark",x,y+117,w,40,{value=sec},true)
            d.rect(x,y+117,w,40,9,activeMark and hot or tile)
            local button=page=="intro" and "用当前画面标记正片开始" or "用当前画面标记片尾开始"
            d.text(x+12,y+137,16,button,white)
            d.text(x+w-12,y+137,16,timeLabel(sec),gold,true,6)
        end
    end
end

local function drawer(d,m,W,H)
    local list=numbers(m)
    local w=368
    local bottom=H-math.ceil(H*.178)-14
    local maxRows=math.min(4,math.max(1,math.floor((bottom-54-227)/49)))
    rows=math.max(1,math.min(maxRows,math.ceil(#list/cols)))
    local newCount = #list
    if slots~=cols*rows or available~=newCount then
        -- 手机回传列表或窗口大小改变时，显示焦点集所在页。
        local n=tonumber((focus or ""):match("^ep(%d+)$"))
        first=find(list,n) or find(list,m.current) or 1
    end
    available,slots=newCount,cols*rows
    if first==0 or first>#list then
        first=math.floor(((find(list,m.current) or 1)-1)/slots)*slots+1
    else first=math.floor((first-1)/slots)*slots+1 end
    -- 最后一页也紧贴实际行数，不留成排空位。
    local visible=math.max(1,math.ceil(math.min(slots,#list-first+1)/cols))
    local h=page=="episodes" and 227+49*visible or page=="settings" and 365 or page=="speed" and 242 or 280
    local x,y=W-w-18,bottom-h
    d.rect(x-3,y+3,w+6,h+5,21,"050709",193)
    d.rect(x-1,y-1,w+2,h+2,19,"464953",18)
    d.rect(x,y,w,h,18,ink)
    x=x+20;w=w-40
    local over=add("close",x+w-27,y+13,34,34,"close",false)
    if over then d.rect(x+w-27,y+13,34,34,17,hot) end
    d.path(x+w-17,y+23,over and white or muted,paths.close)
    if page=="settings" or page=="episodes" then
        for i,name in ipairs({"选集","播放设置"}) do
            local id=i==1 and "episodes" or "settings"
            local bx=x+(i-1)*74
            local t=add("tab"..i,bx-6,y+4,i==1 and 58 or 104,50,id,false)
            d.text(bx,y+29,21,name,page==id and white or (t and gold or muted),true)
            if page==id then d.rect(bx,y+53,i==1 and 40 or 79,3,1,gold) end
        end
        d.rect(x,y+57,w,1,0,edge)
        if page=="episodes" then
            local foot=episodeGrid(d,m,x,y+87,w,list)
            switchRow(d,m,x,foot,w)
        else settings(d,m,x,y+64,w) end
    else choices(d,m,x,y+30,w) end
end

local function mouseTarget()
    local p=mp.get_property_native("mouse-pos")
    if p and p.hover then
        for id in pairs(buttons) do if contains(id,p.x/size,p.y/size) then return id end end
    end
end

redraw=function()
    local m=model()
    local w,h=mp.get_osd_size()
    if not w or w<=0 or h<=0 then return end
    size=math.min(w/460,h/480,math.max(1,h/780))
    local W,H=math.floor(w/size+.5),math.floor(h/size+.5)
    local margins=mp.get_property_native("user-data/osc/margins",{})
    local d=draw.begin()
    buttons,order,visible={},{},{}
    if not ui.open then available=0 end
    if m and m.show and m.current then bar(d,m,W,H,(margins.b or 0)*H) end
    if ui.open and m then drawer(d,m,W,H) end
    if rate.active then
        local bx=W/2-78
        d.rect(bx,36,156,42,21,"11141B",21)
        d.path(bx+18,51,gold,paths.fast)
        local label=rate.direction=="LEFT" and "倍速快退" or "倍速快进"
        d.text(bx+90,57,18,rate.active.."×  "..label,white,true,5)
    end
    -- 控制栏可能晚于 mouse-pos 显示。更新点击范围后，立即检查静止的指针。
    if not ui.open then
        local hit=mouseTarget()
        if hit~=hover then
            hover=hit
            return redraw()
        end
    end
    local data=d.finish()
    if data~=lastData or overlay.res_x~=W or overlay.res_y~=H then
        overlay.res_x,overlay.res_y,overlay.data=W,H,data
        if data=="" then overlay:remove() else overlay:update() end
        lastData=data
    end
    record(m and m.current or 0)
    bindPointer(ui.open or hover~=nil)
end

local keyNames={"UP","DOWN","ENTER","ESC","TAB","PGUP","PGDWN","HOME","END",
    "0","1","2","3","4","5","6","7","8","9","WHEEL_UP","WHEEL_DOWN"}
local function bindKeys(active)
    for _,key in ipairs(keyNames) do
        local name="panel-"..key
        if active then
            mp.add_forced_key_binding(key,name,function() ui.key(key) end,{repeatable=key=="UP" or key=="DOWN"})
        else mp.remove_key_binding(name) end
    end
end

change=function(target)
    local entering=not ui.open and target~="closed"
    if entering then
        rate.release()
        mp.osd_message("",0)
        bindKeys(true)
    elseif target=="closed" and ui.open then
        bindKeys(false)
        refreshTimer:stop()
    end
    page,ui.open,hover,focus,typed=target,target~="closed",nil,nil,""
    local m=model()
    if entering and m.current and m.ip then
        command("refresh")
        refreshTimer:resume()
    end
    if page=="episodes" then
        first=0
        if m then focus=selected(m.current) end
    elseif page=="speed" then
        focus="value"..(find(rate.choices,rate.rate) or 4)
    elseif page=="settings" then focus="speed"
    elseif page~="closed" then focus="value1" end
    redraw()
end

activate=function(id)
    local item=buttons[id]
    local action=item and item.action
    if not action then return end
    if type(action)=="table" then
        local k=page
        if k=="speed" then rate.set(action.value) else command("save",k,action.value) end
        change(model().current and "settings" or "closed")
    elseif type(action)=="number" then
        local m=model()
        change("closed")
        if m and action~=m.current then command("select",action) end
    elseif action=="close" then change("closed")
    elseif action=="toggle" then change(ui.open and "closed" or "episodes")
    elseif action=="auto" then command("auto");redraw()
    elseif action=="backPage" or action=="forwardPage" then
        ui.key(action=="backPage" and "PGUP" or "PGDWN")
    elseif action=="settings" or action=="episodes" or action=="speed" or action=="intro" or action=="outro" then
        change(action)
    else
        local k=page
        change("closed")
        command(action,k)
    end
end

bindPointer=function(active)
    if mouseArea==active then return end
    mouseArea=active
    if active then
        mp.add_forced_key_binding("MBTN_LEFT","episode-click",function()
            local hit=mouseTarget()
            if hit then activate(hit) elseif ui.open then change("closed") end
        end)
    else mp.remove_key_binding("episode-click") end
end

function ui.key(key)
    if not ui.open then return end
    if key=="ENTER" then activate(focus);return end
    if key=="ESC" then
        change((page=="settings" or page=="episodes" or not model().current) and "closed" or "settings")
        return
    end
    local m=model()
    if not m then return end
    if key=="TAB" and m.current then change(page=="episodes" and "settings" or "episodes");return end
    hover=nil
    if page=="episodes" then
        local list=numbers(m)
        local n=tonumber((focus or ""):match("^ep(%d+)$"))
        local k=find(list,n)
        local delta=({LEFT=-1,RIGHT=1,UP=-cols,DOWN=cols,PGUP=-slots,PGDWN=slots,
            WHEEL_UP=-slots,WHEEL_DOWN=slots})[key]
        local index
        if key:match("^%d$") then
            typed=typed..key
            local value=typed
            mp.add_timeout(1.4,function() if typed==value then typed="" end end)
            index=find(list,tonumber(typed))
        elseif key=="HOME" then index=1
        elseif key=="END" then index=#list
        elseif delta and math.abs(delta)==slots and not (key=="UP" or key=="DOWN") then
            if (delta>0 and first+slots<=#list) or (delta<0 and first>1) then index=first+delta end
        elseif k and delta and k+delta>=1 and k+delta<=#list then index=k+delta
        elseif k and key=="UP" then index=1 end
        if index then
            focus=selected(list[index])
            first=math.floor((index-1)/slots)*slots+1
        elseif delta and math.abs(delta)<=cols and not key:find("WHEEL") and not key:find("PG") then
            local i=find(order,focus) or 1
            local nextItem=k and key=="DOWN" and (math.min(slots,#list-first+1)+1) or i+(delta>0 and 1 or -1)
            focus=order[nextItem] or focus
        end
    else
        local step=(page=="settings") and 1 or 4
        local i=find(order,focus) or 1
        local delta=({LEFT=-1,RIGHT=1,UP=-step,DOWN=step})[key]
        if delta then focus=order[math.max(1,math.min(#order,i+delta))] end
    end
    redraw()
end

function ui.toggle()
    local w,h=mp.get_osd_size()
    if not w or w<340 or h<220 then return false end
    local m=model()
    if not m then return false end
    change(ui.open and "closed" or (m.current and "episodes" or "speed"))
    return true
end

function ui.reset()
    refreshTimer:stop()
    if ui.open then bindKeys(false) end
    page,ui.open,hover,focus,lastData="closed",false,nil,nil,nil
    buttons,order,visible,available={},{},{},0
    bindPointer(false)
    overlay:remove()
    record(0)
end

function ui.bind(getModel,dispatch,speed)
    model,command,rate=getModel,dispatch,speed
    ui.refresh=redraw
    refreshTimer=mp.add_periodic_timer(5,function() if ui.open then command("refresh") end end)
    refreshTimer:stop()
    mp.observe_property("mouse-pos","native",function()
        local nextTarget=mouseTarget()
        if hover~=nextTarget then hover=nextTarget;redraw() end
    end)
    mp.observe_property("user-data/osc/margins","native",redraw)
    mp.observe_property("osd-dimensions","native",redraw)
    mp.register_event("shutdown",ui.reset)
end

return ui
