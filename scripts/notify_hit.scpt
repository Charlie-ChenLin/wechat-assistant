on run argv
    set alertTitle to "微信签到提醒"
    set alertSubtitle to "目标群"
    set alertBody to "检测到签到相关消息"
    set level to 1

    if (count of argv) >= 1 then set alertTitle to item 1 of argv
    if (count of argv) >= 2 then set alertSubtitle to item 2 of argv
    if (count of argv) >= 3 then set alertBody to item 3 of argv
    if (count of argv) >= 4 then
        try
            set level to (item 4 of argv) as integer
        end try
    end if

    display notification alertBody with title alertTitle subtitle alertSubtitle

    if level >= 2 then
        beep
    end if

    if level >= 3 then
        beep 2
    end if

    return "ok"
end run
