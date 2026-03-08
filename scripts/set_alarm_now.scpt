on run argv
    set alarmName to "微信群-签到"
    set alarmBody to "检测到签到消息"
    set mode to "both"
    set clockShortcutName to "微信签到-时钟闹钟"

    if (count of argv) >= 1 then set alarmName to item 1 of argv
    if (count of argv) >= 2 then set alarmBody to item 2 of argv
    if (count of argv) >= 3 then set mode to item 3 of argv
    if (count of argv) >= 4 then set clockShortcutName to item 4 of argv

    if mode is not "alarm" and mode is not "reminder" and mode is not "both" and mode is not "clock" then
        set mode to "both"
    end if

    set createReminder to (mode is "reminder" or mode is "both")
    set ringNow to (mode is "alarm" or mode is "both")
    set useClockShortcut to (mode is "clock")

    if createReminder then
        try
            with timeout of 5 seconds
                tell application "Reminders"
                    if not running then launch
                    set targetList to default list
                    set nowDate to (current date)
                    make new reminder at end of reminders of targetList with properties {name:alarmName, body:alarmBody, due date:nowDate}
                end tell
            end timeout
        end try
    end if

    if useClockShortcut then
        set shortcutCommand to "/usr/bin/shortcuts run " & quoted form of clockShortcutName
        try
            do shell script shortcutCommand
            display notification "已触发时钟快捷指令" with title alarmName subtitle "签到闹钟"
            return "ok"
        on error
            -- 快捷指令失败时降级到本地即时响铃，避免漏提醒
            set ringNow to true
        end try
    end if

    if ringNow then
        display notification alarmBody with title alarmName subtitle "签到闹钟"

        set volumeState to get volume settings
        set previousOutputVolume to output volume of volumeState
        set previousAlertVolume to alert volume of volumeState
        set previousMuted to output muted of volumeState

        try
            set volume output muted false
            if previousOutputVolume < 85 then set volume output volume 85
            if previousAlertVolume < 100 then set volume alert volume 100

            repeat 3 times
                do shell script "/usr/bin/afplay '/System/Library/Sounds/Funk.aiff'"
            end repeat
        end try

        beep 4

        try
            say "微信签到提醒"
        end try

        try
            set volume output volume previousOutputVolume
            set volume alert volume previousAlertVolume
            set volume output muted previousMuted
        end try
    end if

    if createReminder and (not ringNow) then
        display notification "已创建提醒事项" with title alarmName subtitle "签到提醒"
    end if

    return "ok"
end run
