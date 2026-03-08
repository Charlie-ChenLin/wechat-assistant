on run argv
    set stepCount to 60
    set dwellSeconds to 0.25
    set startDelaySeconds to 0.6

    if (count of argv) >= 1 then
        try
            set stepCount to (item 1 of argv) as integer
        end try
    end if

    if (count of argv) >= 2 then
        try
            set dwellSeconds to (item 2 of argv) as real
        end try
    end if

    if (count of argv) >= 3 then
        try
            set startDelaySeconds to (item 3 of argv) as real
        end try
    end if

    if stepCount < 1 then return "ok:0"
    if dwellSeconds < 0.05 then set dwellSeconds to 0.05
    if startDelaySeconds < 0 then set startDelaySeconds to 0

    tell application "WeChat" to activate
    delay startDelaySeconds

    tell application "System Events"
        if not (exists process "WeChat") then error "wechat-not-running"

        tell process "WeChat"
            set frontmost to true
            if (count of windows) is 0 then error "wechat-window-not-found"

            set wxWindow to window 1
            set allNodes to entire contents of wxWindow
            set wechatTabButton to missing value

            repeat with nodeRef in allNodes
                try
                    set nodeClass to (class of nodeRef) as text
                    if nodeClass is "button" then
                        set buttonName to ""
                        try
                            set buttonName to (name of nodeRef) as text
                        end try
                        if buttonName is "微信" then
                            set wechatTabButton to nodeRef
                            exit repeat
                        end if
                    end if
                end try
            end repeat

            if wechatTabButton is not missing value then
                click wechatTabButton
                delay 0.2
                set allNodes to entire contents of wxWindow
            end if

            set sessionList to missing value

            repeat with nodeRef in allNodes
                try
                    set nodeClass to (class of nodeRef) as text
                    if nodeClass is "list" then
                        set listName to ""
                        try
                            set listName to (name of nodeRef) as text
                        end try
                        if listName is "会话" or listName is "Chats" then
                            set sessionList to nodeRef
                            exit repeat
                        end if
                    end if
                end try
            end repeat

            if sessionList is not missing value then
                click sessionList
                delay 0.15
            else
                try
                    set wPos to position of wxWindow
                    set wSize to size of wxWindow
                    set clickX to (item 1 of wPos) + ((item 1 of wSize) div 6)
                    set clickY to (item 2 of wPos) + ((item 2 of wSize) div 4)
                    click at {clickX, clickY}
                    delay 0.2
                on error
                    error "session-list-not-found"
                end try
            end if

            repeat with idx from 1 to stepCount
                key code 125
                delay dwellSeconds
                key code 36
                delay dwellSeconds
            end repeat
        end tell
    end tell

    return "ok:" & stepCount
end run
