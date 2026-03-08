on run argv
    tell application "System Events"
        if not (exists process "WeChat") then return ""

        tell process "WeChat"
            set bestArea to 0
            set bestPos to {0, 0}
            set bestSize to {0, 0}

            repeat with oneWindow in windows
                try
                    set p to position of oneWindow
                    set s to size of oneWindow
                    set area to (item 1 of s) * (item 2 of s)
                    if area > bestArea then
                        set bestArea to area
                        set bestPos to p
                        set bestSize to s
                    end if
                end try
            end repeat

            if bestArea is 0 then return ""
            return (item 1 of bestPos as text) & "," & (item 2 of bestPos as text) & "," & (item 1 of bestSize as text) & "," & (item 2 of bestSize as text)
        end tell
    end tell
end run
