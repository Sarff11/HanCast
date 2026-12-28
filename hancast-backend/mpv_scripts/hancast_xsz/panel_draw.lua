-- 明确指定字体、基准分辨率与色彩，避免受用户字幕描边和字号设置影响。
local draw = {}
local format, floor = string.format, math.floor
local function round(x) return floor(x + .5) end
local function ass(color) return color:sub(5,6)..color:sub(3,4)..color:sub(1,2) end

function draw.begin()
    local lines = {}
    local function tag(x,y,an,c,alpha)
        return format("{\\an%d\\pos(%d,%d)\\bord0\\shad0\\blur0\\fscx100\\fscy100\\1c&H%s&\\1a&H%02X&",
            an,round(x),round(y),ass(c),alpha or 0)
    end
    local function path(x,y,c,p,a)
        lines[#lines+1]=tag(x,y,7,c,a).."\\p1}"..p.."{\\p0}"
    end
    local function rect(x,y,w,h,r,c,a)
        w,h=round(w),round(h)
        if w<1 or h<1 then return end
        r=math.min(r,w/2,h/2)
        if r<=0 then
            path(x,y,c,format("m 0 0 l %d 0 %d %d 0 %d",w,w,h,h),a)
            return
        end
        local v=round(r*.448)
        r=round(r)
        path(x,y,c,format("m %d 0 l %d 0 b %d 0 %d %d %d %d l %d %d b %d %d %d %d %d %d l %d %d b %d %d 0 %d 0 %d l 0 %d b 0 %d %d 0 %d 0",
            r,w-r, w-v,w,v,w,r, w,h-r, w,h-v,w-v,h,w-r,h, r,h, v,h,h-v,h-r, r,v,v,r),a)
    end
    local function text(x,y,size,value,color,bold,align)
        local t=tostring(value):gsub("[{}\\\r\n]"," ")
        lines[#lines+1]=tag(x,y,align or 4,color)..
            format("\\fnMicrosoft YaHei UI\\fs%d\\b%d\\fsp0}",size,bold and 1 or 0)..t
    end
    return {rect=rect, path=path, text=text, finish=function() return table.concat(lines,"\n") end}
end

-- UTF-8 安全截短长剧名，给右侧操作预留空间。
function draw.truncate(s,limit)
    local n,size=0,0
    for ch in s:gmatch("[%z\1-\127\194-\244][\128-\191]*") do
        size=size+(#ch>1 and 1 or .6)
        if size>limit then return s:sub(1,n).."…" end
        n=n+#ch
    end
    return s
end
return draw
