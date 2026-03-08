on run argv
    if (count of argv) = 0 then return ""
    set targetGroup to item 1 of argv
    if targetGroup is "" then return ""

    set oldClipboard to ""
    try
        set oldClipboard to the clipboard as text
    end try

    tell application "WeChat" to activate
    delay 0.3

    tell application "System Events"
        tell process "WeChat"
            set frontmost to true
            keystroke "f" using {command down}
            delay 0.25
            keystroke "a" using {command down}
            key code 51
            set the clipboard to targetGroup
            keystroke "v" using {command down}
            delay 0.35
            key code 36
        end tell
    end tell

    try
        set the clipboard to oldClipboard
    end try

    return "ok"
end run
