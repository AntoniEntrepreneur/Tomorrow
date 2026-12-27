# Tomorrow

Personal next-day planner: the night before, produce a believable wake-to-sleep Plan for tomorrow.

## Language

**Plan**:
The schedule for one calendar day, produced the night before from a Session, spanning wake to sleep. A one-shot artifact for that day — generate it, use it; mid-day reshuffling is out of scope. Distinct from the Session. A Plan whose date is before today is discarded so Plans do not accumulate.
_Avoid_: Schedule, agenda, timeline (as the name of the object)

**Plan date**:
The calendar day a Session is constructing a Plan for. If local time is before Defaults' wake, Plan date is today (the coming wake); otherwise it is tomorrow.
_Avoid_: Target date, session date, schedule date

**Session**:
The mutable night-before construction of a Plan for one Plan date: day bounds, Drafts, Anchors, Flex, and To-dos. One Session per Plan date. Submit does not end it; Reset blanks it; when the Plan date rolls, an unfinished Session is gone. An Anchor, Flex, or Draft added automatically (a Daily Activity, or an item imported from iCloud) carries that origin; an item with no origin is one you added, promoted, or inserted yourself. Only items you added yourself, and To-dos, count toward "the Session has items" for Day Template purposes.
_Avoid_: Wizard, editor, draft (as the name of the whole)

**Submit**:
Writing a Plan from the current Session. Allowed only when no Draft remains, every Flex is placed, and no finalization blocker remains. To-dos never block Submit. Does not end the Session; a later Submit overwrites that Plan date's Plan.
_Avoid_: Save, export, publish, write

**Reset**:
Discard the Session's contents to a blank Session for the same Plan date, then re-import iCloud items and re-add every Daily Activity as an unplaced Flex, the same as a brand-new Session. Reset forgets which iCloud items were imported before, so an imported item you Dropped comes back. Does not delete an existing Plan. A single undoable step, including the re-imported items and re-added daily Flex.
_Avoid_: Start over, clear, new session, discard (as the name of this act)

**Undo**:
Restore the previous Session from a short stack of snapshots. Covers Session mutations including Drop, Reset, and every To-do change (add, edit, Drop, conversion). Does not touch Plan HTML.
_Avoid_: revert, history, revision

**Redo**:
Restore a Session snapshot that Undo pushed aside. Does not touch Plan HTML.
_Avoid_: unrevert, history, revision

**Anchor**:
A Plan item locked to a clock start that other items must respect. It must occupy time: an end time, an explicit duration, a Template/library default duration, or a duration you give when asked. Anchors may not overlap each other or sit outside day bounds.
_Avoid_: Appointment, fixed commitment, hard event

**Flex**:
A Plan item with a known duration but no fixed start; it must be placed into a free gap on the Plan.
_Avoid_: Soft task, duration task, floating block

**Day bounds**:
The wake time and sleep time that define the Plan's temporal envelope for that day. Pre-filled from Defaults when a Session starts; editable on the Session. Changing them does not rewrite Defaults. Sleep at or before wake (clock-time) is a same-day-name for a time that falls after midnight: the envelope always runs wake → wake+24h, never wake → midnight. Wake equal to sleep is invalid (zero-length day) and blocks Submit. An Anchor may likewise fall after midnight; its position is judged by the same wake-relative offset, not by raw clock time.
_Avoid_: Availability, working hours, confirmed bounds

**Gap**:
A contiguous stretch of free time on the Plan between day bounds and Anchors, into which Flex can be placed.
_Avoid_: Slot, window, free block

**Draft**:
Something captured during a Session that is not yet an Anchor, Flex, or To-do. A Plan is not finished while any Draft remains. A Draft imported from a date-only or clashing iCloud reminder carries that reminder's note, read-only, shown muted; a Draft imported from a clashing calendar event, or one added by hand, never carries a note. The note becomes the To-do's note on promotion.
_Avoid_: Inbox item, untimed task, note (as the name of the whole concept)

**To-do**:
A named thing to do sometime tomorrow, with an optional multi-line note, that has no start and no duration and takes no part in Gaps or wake-relative offsets. A Draft can be promoted to a To-do with no further input. A To-do can be converted into a Flex (given a duration) or an Anchor (given a start plus duration or end); a Flex can be converted into a To-do. A To-do never becomes a Draft. The finished Plan shows To-dos in their own section, each tickable, below the timeline. Unfinished To-dos do not carry over to the next Session.
_Avoid_: Task, errand, reminder (reminder means the iCloud source)

**Day Template**:
A reusable seed of Anchors and/or Flex for a whole Plan date, copied into tonight's Session as a starting point. It does not place Flex into Gaps. A Day Template is identified by its name — unique among Day Templates ignoring letter case and punctuation — and can be edited in place in the Library; renaming it never breaks a reference to it. A Day Template may be assigned as the default for one weekday (at most one Day Template per weekday) or left unassigned, reachable only by manually choosing it. Applying a Day Template — by weekday default or manual choice — is only possible when the Session holds nothing you added yourself (Daily Activities and imported iCloud items don't block it); it seeds, it does not merge with what you added. Before seeding, it removes every Daily Activity it duplicates — by Activity Template reference, or by name ignoring letter case, whether the duplicating entry is an Anchor or a Flex — even one already placed or resized; the Day Template's version wins. Only the duplicates are removed; other Daily Activities stay. Removal and seeding are one undoable step. Entries may define a Checklist to attach, or reference an Activity Template — a reference always follows that Activity Template's current Anchor/Flex shape, so switching the Activity Template's shape never makes it disappear from the Day Template. An Anchor entry, whether written directly in the Day Template or via an Anchor-shaped Activity Template reference, may be given as a fixed start plus either a duration or an end time; an end at or before the start means after midnight, and an end equal to the start is rejected. A Plan already written from a Day Template never changes when the Day Template is edited afterward.
_Avoid_: Template (ambiguous with Activity Template), default plan, preset schedule, routine

**Activity Template**:
A single reusable Anchor-shaped or Flex-shaped Plan item — name, a fixed start or a duration, and an optional Checklist — that can be inserted into a Session on its own, independent of any Day Template. Identified by its name — unique among Activity Templates ignoring letter case and punctuation, though it may share a name with a Checklist — and editable in place in the Library; renaming it never breaks a Day Template's or Session's reference to it. Reachable by browsing a picker, or by autocomplete: a typed Draft/Anchor/Flex name that matches an Activity Template suggests the whole bundle (start or duration, plus Checklist) and takes precedence over a bare Checklist name match. Anchor-shaped, it takes a fixed start plus either a duration or an end time (an end at or before the start means after midnight; an end equal to the start is rejected). Adding or removing its start switches it between Anchor-shaped and Flex-shaped. A Flex-shaped Activity Template can be marked daily, making it a Daily Activity; an Anchor-shaped one (with a fixed start) cannot. Editing an Activity Template, daily or not, never changes a copy already sitting in a Session; the edit takes effect the next time a Session is built, Reset, inserted into, or seeded from a Day Template. A Plan already written never changes when the Activity Template is edited afterward.
_Avoid_: Routine, preset item, snippet

**Daily Activity**:
An Activity Template marked daily. Added to every new Session, and re-added on every Reset, as an unplaced Flex carrying its name, duration, and Checklist. Always Flex-shaped — a fixed start (and so an end time) is rejected. Library edits to a Daily Activity never change a Session already holding a copy of it; the edit takes effect the next time a Session is built or Reset. Dropping a daily Flex is undoable like any other Drop, and leaves no trace or memory of the Drop. Inserting a Daily Activity by hand adds another copy that counts as one you added yourself, not as a Daily Activity.
_Avoid_: Habit, routine, required

**Checklist**:
A list of things to bring or do, attached to a Plan item and shown with that item on the finished Plan. It comes in two kinds: a named, reusable Checklist that lives in the Library and is attached by reference, or a one-time list of rows typed directly onto a single Anchor or Flex, belonging only to that Session item and never written to the Library. A Library Checklist is identified by its name — unique among Checklists ignoring letter case and punctuation, though it may share a name with an Activity Template — and is editable in place, its items given one per line; renaming it never breaks a reference to it. Because it is attached by reference, editing its items shows up the next time a referencing Session item is Submitted, without touching a Plan already written. On the finished Plan, rows can be checked off during the day either way; a one-time list's bundle is labelled by its item's name rather than a Checklist name. A Day Template entry or an Activity Template may pre-attach a Library Checklist only — reusable objects never carry one-time rows. Editing the rows of an item that references a Library Checklist detaches it, converting the item to its own one-time copy; promoting a one-time list copies its rows out into a new Library Checklist without changing the item. Deleting a Checklist or Activity Template still referenced by a Day Template entry, or still attached to an item in an in-progress Session, is allowed — the reference goes stale rather than blocking the deletion.
_Avoid_: Packing list, subtasks (unless they are literally checklist rows)

**Drop**:
An explicit decision to remove an Anchor, Flex, Draft, or To-do from tomorrow so the Plan can finish honestly. The item is gone from the Plan — no not-today list, no note on the Plan. Dropping shows a toast naming what was dropped and offers Undo, which can restore it until that step ages off the stack.
_Avoid_: Defer, snooze, skip (unless we later define those)

**Defaults**:
Your usual day bounds (wake and sleep) used to pre-fill the Session.
_Avoid_: Settings, preferences (as the name of this concept)
