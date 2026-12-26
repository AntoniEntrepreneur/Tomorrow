// PROTOTYPE. Made-up days. a = Anchor, f = Flex (no start = unplaced), d = Draft, t = To-do.
const WEATHER = { summary: "Light rain, 6 to 11°", hourly: [["08","🌧",6],["10","🌧",7],["12","☁️",9],["14","⛅",11],["16","⛅",10],["18","☁️",8],["20","☁️",7],["22","🌙",6]] };
const a = (name, start, dur, x = {}) => ({ type: "a", name, start, dur, ...x });
const f = (name, dur, start = null, x = {}) => ({ type: "f", name, dur, start, ...x });
const d = (name, x = {}) => ({ type: "d", name, ...x });
const t = (name, note = "", x = {}) => ({ type: "t", name, note, ...x });
const cloud = { src: "iCloud" }, daily = { src: "daily" };

const DAYS = {
  empty: { wake: "07:00", sleep: "23:00", offer: true, items: [] },
  typical: { wake: "07:00", sleep: "23:00", items: [
    f("Morning routine", 45, "07:00", daily),
    a("Team standup", "09:30", 15, cloud),
    f("Write project brief", 75, "09:45"),
    a("Design review", "11:30", 60, cloud),
    a("Lunch with Robin", "13:00", 60),
    a("Physio", "17:15", 45, { check: "Physio bag" }),
    a("Dinner at Ola's", "19:30", 90),
    f("Groceries", 45), f("Stretching", 20, null, daily),
    d("Call the bike shop", cloud), d("Look at train times"),
    t("Reply to landlord"), t("Water the plants"),
  ] },
  busy: { wake: "06:30", sleep: "00:30", items: [
    f("Morning routine", 45, "06:30", daily),
    a("School run", "07:45", 40),
    a("Team standup", "09:00", 15, cloud),
    a("Quarterly planning", "09:30", 90, cloud),
    a("Dentist", "10:30", 60, cloud),
    a("Lunch with Robin", "12:30", 60),
    f("Write project brief", 90, "13:45"),
    a("1:1 with Sam", "15:30", 30, cloud),
    a("Parents' evening", "17:00", 45, { check: "School folder" }),
    a("Swimming", "18:30", 75, { check: "Swim bag" }),
    f("Cook dinner", 45, "20:00"),
    a("Call with Aunt Jo", "21:15", 30),
    f("Groceries", 45), f("Stretching", 20, null, daily), f("Fix the shelf", 60), f("Pack for the weekend trip", 40), f("Read", 30, null, daily),
    d("Call the bike shop", { ...cloud, late: true }), d("Look at train times"), d("Renew library card", cloud),
    d("Birthday present for Kim", { ...cloud, note: "Ideas: ceramic mug, the plant book" }), d("Boiler service"),
    d("Send the signed form back to the school office", cloud), d("Parcel pickup", { ...cloud, late: true }), d("Ask Sam about Friday"), d("Charge headphones"),
    t("Reply to landlord", "Ask about:\n- the radiator in the small room\n- whether the bike shed key can be copied\n- the date of the next inspection\nThey prefer email. Mention that weekday mornings before nine are easiest for a visit, and attach the photos from Tuesday."),
    t("Water the plants"), t("Back up photos"),
  ] },
};
const LIBRARY = [
  a("Football training", "18:00", 90, { check: "Kit bag" }), a("Weekly review", "16:00", 45),
  f("Deep work", 90), f("Laundry", 30), f("Long walk", 60),
];
