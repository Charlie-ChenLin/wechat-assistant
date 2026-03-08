on run argv
    set alarmName to "微信群-签到"
    set alarmBody to "检测到签到消息"

    if (count of argv) >= 1 then set alarmName to item 1 of argv
    if (count of argv) >= 2 then set alarmBody to item 2 of argv

    try
        tell application "Reminders"
            if not running then launch
            set targetList to default list
            set nowDate to (current date)
            make new reminder at end of reminders of targetList with properties {name:alarmName, body:alarmBody, due date:nowDate}
        end tell
    end try

    display notification alarmBody with title alarmName subtitle "签到闹钟"

    try
        do shell script "afplay '/System/Library/Sounds/Sosumi.aiff' >/dev/null 2>&1 &"
    end try

    beep 2
    return "ok"
end run
