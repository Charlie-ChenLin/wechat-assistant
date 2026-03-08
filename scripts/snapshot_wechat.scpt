on run argv
    set targetGroup to ""
    set recentLimit to 5

    if (count of argv) >= 1 then set targetGroup to item 1 of argv
    if (count of argv) >= 2 then
        try
            set recentLimit to (item 2 of argv) as integer
        end try
    end if

    if recentLimit < 1 then set recentLimit to 1
    if targetGroup is "" then return "[]"

    tell application "System Events"
        if not (exists process "WeChat") then return "[]"
    end tell

    try
        set collectedTexts to {}
        tell application "System Events"
            tell process "WeChat"
                set wxWindow to my pick_main_window(windows)
                if wxWindow is missing value then return "[]"

                set allNodes to entire contents of wxWindow
                repeat with nodeRef in allNodes
                    try
                        if class of nodeRef is static text then
                            set nodeValue to value of nodeRef as text
                            if nodeValue is not "" then
                                copy nodeValue to end of collectedTexts
                            end if
                        end if
                    end try
                    if (count of collectedTexts) >= 240 then exit repeat
                end repeat
            end tell
        end tell

        set deduped to my dedupe_list(collectedTexts)
        set payloads to {}
        set idx to 0

        repeat with itemText in deduped
            set idx to idx + 1
            if idx > recentLimit then exit repeat
            set escapedText to my json_escape(itemText as text)
            set escapedGroup to my json_escape(targetGroup)
            set entry to "{\"group_name\":\"" & escapedGroup & "\",\"message_text\":\"" & escapedText & "\",\"message_id_hint\":\"ax-" & idx & "\"}"
            copy entry to end of payloads
        end repeat

        return "[" & my join_list(payloads, ",") & "]"
    on error
        return "[]"
    end try
end run

on pick_main_window(windowList)
    set bestWindow to missing value
    set bestArea to 0

    repeat with oneWindow in windowList
        try
            set s to size of oneWindow
            set area to (item 1 of s) * (item 2 of s)
            if area > bestArea then
                set bestArea to area
                set bestWindow to oneWindow
            end if
        end try
    end repeat

    return bestWindow
end pick_main_window

on dedupe_list(inputList)
    set outputList to {}
    repeat with currentItem in inputList
        if outputList does not contain currentItem then
            copy currentItem to end of outputList
        end if
    end repeat
    return outputList
end dedupe_list

on join_list(theList, delimiter)
    set oldDelims to AppleScript's text item delimiters
    set AppleScript's text item delimiters to delimiter
    set joined to theList as text
    set AppleScript's text item delimiters to oldDelims
    return joined
end join_list

on json_escape(rawText)
    set t to rawText
    set t to my replace_text(t, "\\", "\\\\")
    set t to my replace_text(t, "\"", "\\\"")
    set t to my replace_text(t, linefeed, "\\n")
    set t to my replace_text(t, return, "")
    return t
end json_escape

on replace_text(theText, searchString, replacementString)
    set oldDelims to AppleScript's text item delimiters
    set AppleScript's text item delimiters to searchString
    set textItems to every text item of theText
    set AppleScript's text item delimiters to replacementString
    set newText to textItems as text
    set AppleScript's text item delimiters to oldDelims
    return newText
end replace_text
