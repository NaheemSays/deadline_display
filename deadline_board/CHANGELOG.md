# Changelog

## 1.10.2 (31 December 2026)

- **Restoring a completed deadline works again.** Restore, beside a deadline on the Completed page, opened the Excel and backup page with the message Choose a backup file first, and the deadline stayed completed. It now goes back to the list with its date, its original date if it was extended, and its type. This had been wrong since version 1.5.0. Nothing was lost by it: every such deadline is still on the Completed page and can be restored now.
- Restoring a whole backup works as before.
- The display's own software is unchanged (1.10.1), and so are the pictures sent to the displays.

## 1.10.1 (30 December 2026)

- **Reset.** The button that clears the filter above the list now says Reset. It said Show all. It does what it did before, on the Deadlines page and on the Completed page.
- **Hearing fee and readiness checks.** When a trial is added, the deadline offered with it is now filled in as Hearing fee + Readiness checks. It said Pay hearing fee. The words can still be changed before it is added. Hearing fee deadlines already in the list keep the words they have.
- **The display's own software is now numbered 1.10.1**, to match the app. Only the number has changed. A display that already runs display software 1.3 works as before and does not need loading again. The app's log says which of the two a display runs.
- The pictures sent to the displays are unchanged, so no display redraws because of this update.
- **Licence.** The app now has one: the Apache License 2.0, which Home Assistant itself uses. The two fonts keep their own licences.
- This is the first version released on GitHub.

## 1.10.0 (28 December 2026)

- **Extension buttons.** On the Edit or extend page, under Record an agreed extension, four buttons fill in the new date due: 7 days, 14 days, 21 days or 28 days after the date now due. The page then says which day that is, and says so when it is a Saturday, a Sunday or a bank holiday. Nothing is recorded until Extend is selected, and a date can still be typed by hand.
- **A date typed with the wrong year.** A trial entered with a date in the first weeks of the year 1 made the page that followed fail, because there is no date 28 days earlier for the hearing fee. That page now opens and offers no hearing fee deadline. In the same way, a deadline entered with the year 9999 has only the extension buttons whose dates exist.
- The display's own software is unchanged (1.3), and so are the pictures sent to the displays.

## 1.9.0 (14 December 2026)

- **Two timings for a TV.** A list too long for a TV is split into pages. Until now every page stayed for the same time. Now the first page, which holds the most urgent deadlines, has a time of its own. There are two settings: Seconds on the first page, and Seconds on each page after it. Each can be from 5 to 3600.
- **A TV that opens a list by its address** (`/tv/all`, or a dashboard's address). The two numbers are in a new card on the Screens page, A TV that opens a list by its address. They start as 20 and 20, which is how the page behaved before. The TV follows a change within a minute, with nothing to do at the TV itself.
- **A rotating screen** (a TV, monitor or tablet added on the Screens page, which opens `/show/NAME`). The two numbers are among that screen's own settings, in place of Seconds on each screen, and on each page of a long list. The first page is the first page of the first screen in the order. Every page after it has the second number: the later pages of a long list, and each of the other screens. A screen set up before this version keeps its one number for both, so it behaves as before until the first is changed.
- An address can still give its own times: `?turn=` as before, and now `?first=` for the first page. An address with `turn` alone keeps every page the same.
- In a rotating screen with more than one screen in its order, a long list now holds its last page until the next screen takes over. Before, its first page came back for a moment.
- The display's own software is unchanged (1.3), and so are the pictures sent to the e-paper displays: they do not need loading again.
- Not yet tried on a real TV: the timings were measured here in the Chrome browser.

## 1.8.0 (8 December 2026)

- **Four bands, each with a tab of its own.** A deadline is in one of four bands by how soon it is due, and each band has a tab of its own colour at the left of the row: Today (which takes in anything overdue), the next working day, This week (the five days after that) and Next week (the seven days after those). A deadline further off has no tab.
- **The next working day is treated like today.** A deadline due on the next working day has a red tab and the largest lettering, as one due today has. It still shows its day and date, written one above the other so that they fit beside the large lettering.
- **Which day that is.** The next working day is the first day after today that is one of the Office days in the settings and not a bank holiday. On a Friday it is Monday, or Tuesday when Monday is a bank holiday. A deadline dated on a day in between, such as a Saturday, is treated the same. The bank holidays are the standard ones in England and Wales, which the app works out for itself. It does not know of a one-off bank holiday, or of other days on which the office is closed.
- **Tab colours.** The tabs start as red for Today, red for the next working day, amber for This week and gold for Next week. On the Types page the card Tabs for deadlines due soon sets each of the four, and has a button that puts them back to these colours. It replaces the card for this week's tab.
- **This week's tab is amber.** It was orange. On a list where another colour had been chosen for it, that colour is kept. Where it had been set to orange, it becomes amber and the History page records the change.
- **Settings.** Days counted as this week, after the next working day (5) and Days counted as next week (7) replace Days counted as this week (7). Either can be 0, which leaves that band out. The old setting is no longer used. Home Assistant should drop it by itself, with a line in its log saying so. Office days now also decide which day is the next working day.
- **What this changes on the display.** Until now the seven days after today had the tab for this week and the middle lettering. Now the next working day is drawn like today, the five days after it are This week in the middle lettering, and the seven days after those are Next week, in the small lettering with a tab.
- The Deadlines page, the TV page, the Home Assistant card and the Excel workbook mark the four bands in the same way. Shows as, on the Deadlines page and in the workbook, now says Next working day and Next week as well. The workbook's Settings sheet lists the bank holidays of three years, from which it finds the next working day for itself.
- Home Assistant: the sensors have two more attributes, `next_working_day` and `next_week`, and `this_week` now counts the days after the next working day. A custom page can use `{{nextday}}` and `{{nextweek}}`, and `{{week}}` likewise counts the days after the next working day.
- A screen without the inks of a tab's colour shows a black tab for today and the next working day, a closely striped tab for this week, and a tab with its stripes further apart for next week.
- **Mended: the names of the settings.** Versions 1.6.0 and 1.7.0 had a fault in the file that gives the settings their names and descriptions on the app's Configuration tab. Home Assistant could not read it, and would have shown the settings by their internal names, such as `week_days`, with no descriptions. The names and descriptions are back. Nothing else was affected.
- **Mended: the TV page on a screen that is not widescreen.** On a 4:3 or 5:4 screen the TV page cut dates and case references short. Their columns now widen on such a screen. A widescreen TV shows the page as before.
- The Excel workbook's notes now say that about 35 characters of a deadline fit on the small screen, as the Deadlines page does, and give the Excel and backup page its full name.
- The display's own software is unchanged (1.3): displays do not need loading again. Every display redraws at its next check, because its picture has changed.
- Not yet tried on a real display: how the tabs look in the inks themselves. The colour chart on the Types page shows amber and gold.

## 1.7.0 (7 December 2026)

- **The header bar stays in place.** The black bar with the page links stays at the top of the window while a page scrolls, on every page of the app. On a narrow window it stays one line high and scrolls sideways. The column headings of the Deadlines, Completed, Types and History tables stay in view beneath it.
- **Sorting.** On the Deadlines and Completed pages, select a column heading to sort by it, and select it again to reverse the order. Type sorts in the order of the Types page, which keeps each family together.
- **Filtering.** The same two pages have a filter above the list: by case reference, by words in the deadline, by type and by a range of dates due. Several can be used together. A yellow line above the list says how many deadlines are shown and how many overdue or due today are hidden, with a button that shows them all again.
- The filter and the sort order are remembered for half an hour after they were last used, so they survive marking a deadline as completed, and then lapse so that a filter left on cannot hide deadlines for long. They change the page only: the displays, the TV page and Home Assistant always show the whole list.
- **Several deadlines for one case.** Under Add a deadline, the button **Add several deadlines for one case** opens a window over the page. It takes one case reference and a row for each deadline: its date, its wording and its type. It starts with five rows and takes up to 30. A row left empty is ignored. If any row cannot be accepted, nothing is added, the window opens again with the reason under that row, and what was typed is kept to correct. Cancel or the Esc key closes the window. A form sent twice, by a double click or by going back, adds its deadlines once.
- The picture sent to the displays is unchanged. The display's own software is unchanged (1.3): displays do not need loading again.

## 1.6.0 (4 December 2026)

- **Mixed colours.** Sixteen more colours for the type tags, each made of two of the display's six inks side by side, pixel by pixel, which the eye blends into one colour at reading distance: Gold, Amber, Orange, Pink, Purple, Light blue, Light green, Lime, Teal, Grey, Brown, Maroon, Navy, Dark green, Olive and Cream. Most are half of each ink in a fine chequer. Gold is yellow with one pixel in four red, and Orange is red with one pixel in four yellow. They are chosen on the Types page like the six plain colours, for a tag's background, its outline or both.
- **Lettering on a mixed colour** has a one-pixel edge, so that the letters stay clean against the pattern.
- **The Experts family is gold.** Every type of the Experts family that was yellow is now Gold. No other type changes colour. The change is made once and recorded on the History page, and the types can be given any other colour on the Types page as before.
- **This week's tab is orange.** The tab at the left of a deadline due this week was yellow. It is now Orange. The colour can be changed on the Types page. The Deadlines page, the TV page and the Home Assistant card mark this week in the same colour. A screen without the inks of the colour chosen keeps its striped tab.
- **Colour chart.** The Types page can put a chart of all 22 colours on a display, in place of its list, for 30 minutes: for choosing colours by the look of the inks themselves, which no monitor can show. The display fetches its list again by itself when the time is up, and the Deadlines and Screens pages say so while the chart is on.
- **A lighter yellow on pages and previews.** Pages, preview pictures and the workbook showed yellow darker than the display's own ink. They now show a lighter yellow. Nothing about the display's yellow changes.
- A screen with fewer inks draws a mixed colour from the inks it has. On a black-and-white screen that gives a grey, black or white.
- Web pages, preview pictures, the TV page and the Excel workbook show a mixed colour as its blend. The Home Assistant card shows the nearest coloured square.
- Tags in the six plain colours are drawn exactly as before. The display's own software is unchanged (1.3): displays do not need loading again.
- Not yet tried on a real display: how the mixed colours look in the inks themselves. The colour chart is there to find out.

## 1.5.0 (4 December 2026)

- **Terminus lettering.** The e-paper picture is lettered in Terminus Bold, a pixel font drawn for screens that cannot smooth their lettering. The lettering used before, DejaVu Sans, can be chosen again in the app's settings. Where a system cannot draw Terminus from its own pixel shapes, the app says so in its log and uses DejaVu.
- **Types moved.** Hire is now VD/Hire, in the Pre-issue family, with a white tag outlined in blue. Agree locus plans and Updated schedule are now in Defence and directions, in green like the other court deadlines. Deadlines, completed records and dashboards carry over. A type the firm had restyled keeps the firm's choices. A dashboard that already showed every other type of the family is given the type too. Each change is made once and recorded on the History page.
- **Renaming.** A type's name can be changed on the Types page. Its deadlines and dashboards follow, and a workbook that still uses the old name imports under the new one.
- **Types belong to the installation.** The types a new installation starts with are in one file, `starter.json`. An existing list keeps its own types whatever that file holds, so a later version with a shorter starter list, or none, removes nothing. Before a new version first changes the list, the app keeps a copy of the file as the old version left it.
- **Backup and restore.** The Excel page, now Excel and backup, downloads one file holding everything (deadlines, types, dashboards, screens, pages, history) and can restore from it.
- **Screens page.** Every screen is listed with its kind, what it shows and how it is connected. New kinds: reTerminal E1001 (black and white), reTerminal E1003 and E1004 (picture only for now), TRMNL and TRMNL X, any other e-paper screen by its size and colours, and TVs and monitors. The lettering can be enlarged two to four times for a large screen. A screen without all six colours gets tags, tabs and overdue dates drawn for the colours it has.
- **The screen's name in the top bar.** Each e-paper screen shows its own name beside the date, in place of the name of the dashboard it shows. The name can be changed, or emptied, on the Screens page. The first display is called All deadlines while it shows every deadline. The top bar no longer says anything about which dashboard a screen shows, so name a screen after what it shows.
- **Display files from the app.** The display's ESPHome file is now inside the app. The Screens page hands it out with the screen's name, its dashboard and Home Assistant's address filled in.
- **TRMNL devices** can be pointed at the app as their server. They register themselves and show the most urgent page of the list.
- **Rotating web screens.** A TV or monitor can rotate between the whole list, dashboards and pages, in a chosen order, with a chosen number of seconds on each.
- **Pages.** Custom HTML pages for TVs and monitors, with live figures and warnings filled in. A page can be on show always, or only while there is something to warn about.
- The first display's picture changes only in its lettering. The display's own software is unchanged (1.3): displays do not need loading again.
- Not yet tried on real devices: the reTerminal E1001 display file, and TRMNL devices.

## 1.4.0 (3 December 2026)

- **Two colours for each type.** A type's tag has a background colour and an outline colour, chosen separately on the Types page. They replace the single screen colour. Existing types keep the look they had.
- **New types.** Court deadline (green), Liability decision time and Portal deadline (both in a new Pre-issue family), Stage 3 hearing and OIC hearing. They are added to an existing list when the app is updated.
- **Dashboards and the new types.** A dashboard that already shows every other type of a family is given that family's new type too, so that nothing is missing from a screen that covers it. The History page records it.
- **Types are listed by family** where a deadline is added and where a dashboard's types are ticked.
- **Outline thickness.** The thickness of the tag outline on the display is a setting, from 1 to 4 pixels. It starts at 2.
- **Excel.** The Types sheet has Background and Outline columns in place of Screen colour. A workbook made by an earlier version can still be imported.
- **Changelog.** This list, and the running version at the foot of every page with a link to it.
- The display's own software is unchanged. Displays do not need loading again.

## 1.3.0 (2 December 2026)

- **Checks by power source.** A display checks every 10 minutes on USB power and every 60 minutes on battery. The two figures are settings, and replace Minutes between checks.
- **Buttons.** The green button refreshes the display. The white buttons turn to the next and the previous page. A display left on a later page goes back to page 1 after five minutes.
- **Display reports.** The Deadlines page shows how each display is powered, what last woke it, and whether it needs newer display software. New entity `binary_sensor.deadline_display_plugged_in`.
- The bottom line of the picture names the buttons that the display's software supports.
- Needs display software 1.3 on the display for the USB power check and the white buttons. A display with older software carries on as before and checks every 60 minutes.

## 1.2.0 (1 December 2026)

- **New types.** Defence, Directions Questionnaire, Medical and Hire, added to an existing list when the app is updated.
- **Hearing fee offer.** Adding a trial offers a hearing fee deadline 28 days earlier, and says when that date falls on a weekend or bank holiday. The number of days is a setting.
- **Dashboards.** A named selection of types can be shown as a page in Home Assistant, on a TV or wall screen, as a card on a Home Assistant dashboard, and on an extra reTerminal.
- **More than one display.** Each display has its own name, status, notices and entities.
- **Excel in the browser.** The list is downloaded, and a workbook uploaded, on the Excel page. The export has the same layout as the import. The share folder is no longer used.

## 1.1.0 (1 December 2026)

- **Notices.** A notice appears in Home Assistant's Notifications and at the top of the Deadlines page when the display stops checking in during office hours, or when its battery is low. It clears itself.
- **Time zone.** The app takes its time zone from Home Assistant.
- **Battery warning.** The low battery warning has a margin, so that it does not flicker on and off around the limit.
- **Faults show sooner.** Straight after being switched on, a display that gets no answer says so at once.

## 1.0.0 (1 December 2026)

- First version.
- **Deadlines page** in the Home Assistant sidebar: add, correct, extend and complete deadlines. The History page records each change and who made it.
- **Picture for the reTerminal E1002.** Date, case reference, deadline, type and original date, with larger text and a red or yellow tab for the most urgent.
- **Timetable.** The app tells the display when to check next: through the day in office hours, and once on other days.
- **Types page** for each type's colour and short label, and an Excel page for loading many deadlines at once.
