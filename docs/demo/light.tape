Output docs/demo/light.gif
Set Shell bash
Set FontSize 18
Set Width 1160
Set Height 380
Set Padding 24
Set Theme "Catppuccin Latte"
Set TypingSpeed 0
Set WindowBar Colorful
Set BorderRadius 10
Set Framerate 12
Hide
Sleep 500ms
Type "export PS1='$ '; clear"
Enter
Sleep 650ms
Show
Set TypingSpeed 45ms
Type "hanapi ask '내일 부산 날씨' | jq -r '.matches[0].run'"
Enter
Sleep 2.2s
Type "hanapi run krdata.weather '부산' --days 1 | jq '.daily[0].short_summary | {date, temperature_min_c, temperature_max_c, rain_probability_max_pct}'"
Enter
Sleep 5s
