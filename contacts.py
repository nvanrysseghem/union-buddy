"""Who do I call? Local 1700's reps, for the page and for the chat.

Everything about a person comes from roster.json. What is here only sorts
them. Nobody is ever dropped: a role nothing below recognises goes under
"Other reps", so a new entry in the file shows up without touching this.

roster.json has "public": false until the Local's list is known to be open
to everybody, and while it is false nothing here says a name or a number.
"""
import json
import re
from datetime import date
from pathlib import Path

ROSTER = Path(__file__).with_name("roster.json")
PLANT = "sterling-heights"      # whose list this is

# key, title, hint, the roles in it, what a member calls it. First match wins.
GROUPS = [
    ("attendance", "Attendance", "Call off work, or reach your rep",
     r"Attendance", r"attendance"),
    ("benefits", "Benefits", "Health care, SUB, pension", r"Benefit Rep",
     r"benefits?|insurance|health ?care|dental|vision|sub pay|pension"),
    ("eap", "Personal or family trouble",
     "Stress, alcohol, drugs, family (EAP)", r"\bEAP\b",
     r"e\.?a\.?p\.?|employee assistance|alcohol|drinking|drugs?|addiction"
     r"|rehab|stress|depress\w*|counsel\w*"),
    ("safety", "Health and safety", "", r"Health & Safety|Ergonomics",
     r"safety|unsafe|hazards?|ergonomics?|ergo"),
    ("tuition", "Tuition help", "TAP", r"^TAP\b",
     r"tuition|school|college|\btap\b"),
    ("leaders", "Team leader selection", "", r"Team Leader Selection",
     r"team leader"),
    ("supplemental", "Supplemental employees", "", r"Supplemental",
     r"supplementals?|temps?|part[- ]?timers?|tpts?"),
    ("trades", "Skilled trades", "", r"Trades", r"trades?|apprentice\w*"),
    ("training", "Training and plant programs", "",
     r"Trainer|Facilitator|Pillar|TPM", r"training|trainer|facilitator"),
]
# Calling a rep is not calling off, and a member who thinks so gets points.
NOT_A_REP = "Calling your attendance rep isn't the same as calling off."
OFFICER = re.compile(
    r"President|Secretary|Trustee|Sergeant|Guide|Board Member|Chairperson")
DIVISION = re.compile(r"Committeeman,? Division (\d+) \(Depts? ([^)]*)\)")


# A steward answers for a shift, so with none in the file the page does not
# ask for one.
NO_STEWARDS = ("Each shift has its own stewards, and they come first. We don't "
               "have their names yet. Your committeeman or the hall can tell "
               "you who yours is.")
UNITS = "Caravan Facilities and MacLellan"
SHIFTS = {"1st": r"1st|first|days?", "2nd": r"2nd|second|afternoons?",
          "3rd": r"3rd|third|midnights?|nights?"}


def departments(text):
    return [{"number": d.split()[0], "name": " ".join(d.split()[1:])}
            for d in text.split(", ")]


def load(path=None):
    """The roster, or None while it is not for the public."""
    try:
        roster = json.loads(Path(path or ROSTER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return roster if roster.get("public") is True else None


def person(p):
    role = re.sub(r"^UAW ", "", p["role"])
    role = DIVISION.sub(r"Division \1 committeeman", role)
    return {"name": p["name"], "role": role,
            "phones": p.get("phones") or [], "ext": p.get("ext") or "",
            "hours": p.get("hours") or ""}


def steward(p, names):
    """One of roster["stewards"]: a department's, or a contractor unit's."""
    teams = f"teams {p['teams']}" if p.get("teams") else ""
    return {**person({**p, "role": f"{p['unit']} steward, {p['shift']} shift"
                      if p.get("unit") else f"{p['shift']} shift chief steward"}),
            "shift": p["shift"], "teams": teams, "area": p.get("area") or "",
            "departments": [{"number": d, "name": names.get(d, "")}
                            for d in p.get("departments") or []]}


def page(roster):
    """Everybody once, sorted by what a member would come looking for."""
    out = {"as_of": roster["as_of"], "reps_as_of": roster["reps_as_of"],
           "hall": roster["hall"],
           "call_off": roster["call_off"], "not_a_rep": NOT_A_REP,
           "divisions": [], "stewards": [], "groups": [], "officers": []}
    groups = {key: [] for key, *_ in GROUPS}
    other = []
    for p in roster["people"]:
        role, who = p["role"], person(p)
        division = DIVISION.search(role)
        if division:
            out["divisions"].append({"division": int(division[1]), **who,
                                     "departments":
                                     departments(division[2])})
        elif p.get("phones") == [roster["hall"]]:
            continue            # the hall itself, which has its own place
        elif OFFICER.search(role):
            out["officers"].append(who)
        else:
            key = next((k for k, _, _, roles, _ in GROUPS
                        if re.search(roles, role)), None)
            (groups[key] if key else other).append(who)
    out["divisions"].sort(key=lambda d: d["division"])
    names = {d["number"]: d["name"] for x in out["divisions"]
             for d in x["departments"]}
    listed = roster.get("stewards") or {"people": []}
    everyone = [steward(p, names) for p in listed["people"]]
    out["stewards"] = [s for s in everyone if s["departments"]]
    units = [s for s in everyone if not s["departments"]]
    if everyone:
        out["stewards_as_of"] = listed["as_of"]
    if not out["stewards"]:
        out["no_stewards"] = NO_STEWARDS
    for key, title, hint, *_ in GROUPS:
        if groups[key]:
            out["groups"].append({"key": key, "title": title, "hint": hint,
                                  "people": groups[key]})
    if units:
        out["groups"].append({"key": "units", "title": UNITS, "hint":
                              "Stewards for those units", "people": units})
    if other:
        out["groups"].append({"key": "other", "title": "Other reps",
                              "hint": "", "people": other})
    return out


# --- in the chat ----------------------------------------------------------

# Two ways of asking for a person. Anything else is a question for the
# contract, and "who" alone is not enough: "who is covered by dental" is one.
CALL = re.compile(
    r"\bwho\b[^?.!]{0,30}\b(?:call|contact|talk to|speak (?:to|with)|see|ask"
    r"|text|reach|go to)\b"
    r"|\bhow (?:do|can) (?:i|we) (?:call|contact|reach|get (?:a )?hold of"
    r"|get in touch with)\b"
    r"|\b(?:phone|cell|telephone|contact) (?:number|info\w*)\b"
    r"|\bnumber (?:for|to) (?:the |my |our |a |an )?(?:[\w&]+ ){0,3}"
    r"(?:reps?|office|hall|committee\w+|president|department)\b", re.I)
COMMITTEE = r"committee ?(?:man|men|person|people|persons|woman|women)"
WHO_IS = re.compile(
    r"\bwho(?:['\u2019]?s| is| are)\s+(?:the|my|our)\s+(?:[\w&/]+\s+){0,3}?"
    rf"(?:reps?|representatives?|stewards?|{COMMITTEE})\b", re.I)
HALL = re.compile(r"\b(?:union |local )?hall\b", re.I)


# Wanting the number to call off work. Not the rules for it, which are the
# contract's, nor call-in pay, nor how many times before there is trouble.
CALL_OFF = re.compile(
    r"\b(?:call|report)(?:ing)?[- ]?(?:off|in|out)[- ](?:sick |phone )?"
    r"(?:number|line|hotline)\b"
    r"|\b(?:number|line)\b(?! of)[^?.!]{0,30}\b(?:call|report)(?:ing)?[- ]"
    r"(?:off|out|in sick)\b"
    r"|\bwho (?:do|should|can) (?:i|we) (?:call|contact|tell)\b[^?.!]{0,40}"
    r"\b(?:(?:call|report)(?:ing)? (?:off|out|in sick)|i['\u2019]?m sick"
    r"|miss(?:ing)? work|(?:can['\u2019]?t|not) (?:make it|come|coming) in)\b"
    r"|\bhow (?:do|can|should) (?:i|we) (?:call|report) (?:off|out|in sick)"
    r"(?: (?:from |of )?work| today| tonight| tomorrow)*\s*[?.!]*$", re.I)


def call_off(roster):
    return f"**To call off work, call {link(roster['call_off'])}.**"


def link(number):
    return f"[{number}](tel:+1{re.sub(r'[^0-9]', '', number)})"


def day(iso):
    d = date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def covers(p):
    """"9170 Chassis 1, teams 1-9", or "3320, 3330, 3331"."""
    depts = ", ".join(
        f"{d['number']} {'' if p.get('area') else d['name']}".strip()
        for d in p["departments"])
    return ", ".join(x for x in (f"{depts} {p.get('area') or ''}".strip(),
                                 p.get("teams")) if x)


def in_teams(number, teams):
    return any(int(a) <= number <= int(b or a) for a, b in
               re.findall(r"(\d+)(?:-(\d+))?", teams))


def hall(roster):
    return {"name": "Local 1700 hall", "role": "switchboard",
            "phones": [roster["hall"]]}


def line(who):
    where = " or ".join(link(n) for n in who["phones"])
    return f"- **{who['name']}**, {who['role']}: " + (
        where or "no number listed, ask through the hall") + (
        f". Office hours {who['hours']}" if who.get("hours") else "")


def source(people, data):
    """Which of the Local's pages these came from, and how old it is."""
    names = {p["name"] for p in people}

    def among(group):
        return names & {p["name"] for p in group}
    units, reps = ([p for g in data["groups"] if (g["key"] == "units") is unit
                    for p in g["people"]] for unit in (True, False))
    if among(data["stewards"] + units):
        return ("Stewards are from Local 1700's page, last updated "
                f"{day(data['stewards_as_of'])}.")
    if among(reps):
        return ("From Local 1700's page of reps, last updated "
                f"{day(data['reps_as_of'])}.")
    return f"From Local 1700's own list, checked {day(data['as_of'])}."


def answer(question, roster):
    """The people a member asked for, or None to leave it to the contract."""
    if not roster:
        return None
    if CALL_OFF.search(question):
        return f"{call_off(roster)}\n\n{NOT_A_REP}"
    data = page(roster)
    asking, note = CALL.search(question), ""
    named = [p for p in roster["people"] if p["name"] != "Local 1700 Hall"
             and any(re.search(rf"\b{re.escape(n)}\b", question, re.I)
                     for n in [p["name"], *(p.get("aliases") or [])]
                     if " " in n)]
    if named:
        title, people = "", [person(p) for p in named]
    elif not asking and not WHO_IS.search(question):
        return None
    elif re.search(rf"\b(?:stewards?|{COMMITTEE})\b", question, re.I):
        words = set(re.findall(r"[a-z0-9]+", question.lower()))

        def mine(group):
            return [d for d in group if any(
                {x["number"], x["name"].lower()} & words
                for x in d["departments"])]

        def where(group):
            return [{**d, "role": f"{d['role']} ({covers(d)})"} for d in group]
        people, title = where(mine(data["divisions"])), ""
        if re.search(r"\b(?:caravan|mac ?lellan)\b", question, re.I):
            people = next((g["people"] for g in data["groups"]
                           if g["key"] == "units"), None)
            if not people:
                return None
            title = UNITS
        elif re.search(r"\bstewards?\b", question, re.I):
            shift = next((s for s, said in SHIFTS.items() if re.search(
                rf"\b(?:{said})\b", question, re.I)), None)
            team = re.search(r"\bteam (\d+)\b", question, re.I)
            stewards = [s for s in mine(data["stewards"])
                        if shift in (None, s["shift"])
                        and not (team and s["teams"] and not
                                 in_teams(int(team[1]), s["teams"]))]
            named_area = [s for s in stewards if s["area"]
                          and s["area"].lower() in question.lower()]
            stewards = named_area or stewards
            if stewards:
                people = where(stewards) + people
            elif mine(data["stewards"]):
                note = (f"The Local's page doesn't list a {shift or ''} shift "
                        "steward for that. ").replace("  ", " ") + (
                    "Your committeeman" if people else "The hall"
                    ) + " can tell you who it is."
                people = people or [hall(roster)]
            elif data["stewards"]:
                title = "Your steward depends on your department and shift"
                note = ("Open **Who do I call?** in the menu and pick both. "
                        "Or start with your committeeman:")
            else:
                note = NO_STEWARDS
        elif not people:
            title = "Your committeeman depends on your department"
        people = people or where(data["divisions"])
    else:
        key = next((k for k, *_, said in GROUPS
                    if re.search(rf"\b(?:{said})\b", question, re.I)), None)
        group = next((g for g in data["groups"] if g["key"] == key), None)
        if group:
            title, people = group["title"], group["people"]
            if key == "attendance":
                note = f"{call_off(roster)} {NOT_A_REP}"
        elif asking and HALL.search(question):
            title, people = "", [hall(roster)]
        else:
            return None
    return "\n\n".join(x for x in (
        f"**{title}**" if title else "", note,
        "\n".join(line(p) for p in people),
        f"Union hall: {link(roster['hall'])}" if people[0]["phones"]
        != [roster["hall"]] else "",
        source(people, data) + " Reps change, so if a number is wrong, call the hall.",
    ) if x)


# --- somebody in danger -----------------------------------------------------

# Before anything else the chat does, and never logged or counted. Not "hurt
# myself": "I hurt myself at work" is a question about workers' comp.
CRISIS = re.compile(
    r"\bkill(?:ing)? (?:my|him|her|them)sel(?:f|ves)\b"
    # Nor "I'm going to hurt myself lifting these", which is about the job.
    r"|\b(?:want(?:s|ed|ing)? to|thinking (?:about|of)) (?:hurt|harm)(?:ing)?"
    r" (?:my|him|her|them)sel(?:f|ves)\b"
    r"|\bend(?:ing)? (?:my|his|her|their) (?:own )?li(?:fe|ves)\b"
    r"|\btak(?:e|ing) (?:my|his|her|their) own li(?:fe|ves)\b"
    r"|\bwants? to die\b|\bwish i (?:was|were) dead\b"
    r"|\b(?:don['\u2019]?t|do not|doesn['\u2019]?t) want to (?:live|be alive)\b"
    r"|\bsuicidal\b"
    r"|\b(?:thinking (?:about|of)|considering|commit(?:ting)?) suicide\b"
    r"|\bmatarme\b|\bsuicidarme\b|\bquitarme la vida\b|\bquiero morir\b"
    r"|\bme (?:tuer|suicider)\b|\benvie de mourir\b"
    r"|\bmettre fin (?:\u00e0|a) mes jours\b", re.I)

CRISIS_WORDS = {
    "en": ("**Call or text [988](tel:988) now.** It's free and open "
           "any time, day or night. Call for yourself, or because you're "
           "worried about somebody else.\n\n"
           "If anyone is in danger right now, call [911](tel:911).\n\n"
           "You don't have to handle this alone. If you can, go be with "
           "someone you trust.",
           "Your union EAP reps are there for this too:"),
    "es": ("**Llama o env\u00eda un mensaje de texto al [988](tel:988) "
           "ahora.** Es gratis y est\u00e1 abierto a cualquier hora. "
           "En espa\u00f1ol: llama y oprime 2, o env\u00eda AYUDA. Llama por ti o porque te "
           "preocupa otra persona.\n\n"
           "Si alguien est\u00e1 en peligro ahora mismo, llama al "
           "[911](tel:911).\n\n"
           "No tienes que enfrentar esto a solas. Si puedes, ve con alguien "
           "de confianza.",
           "Los representantes de EAP de tu sindicato tambi\u00e9n "
           "pueden ayudarte:"),
    "fr": ("**Appelez ou textez le [988](tel:988) maintenant.** C'est "
           "gratuit et ouvert \u00e0 toute heure. Appelez "
           "pour vous ou parce que vous vous inqui\u00e9tez pour quelqu'un."
           "\n\nSi quelqu'un est en danger en ce moment, appelez le "
           "[911](tel:911).\n\n"
           "Vous n'avez pas \u00e0 vivre cela seul. Si vous le pouvez, "
           "rejoignez une personne de confiance.",
           "Les repr\u00e9sentants EAP de votre syndicat sont l\u00e0 "
           "aussi\u00a0:"),
}


def crisis(question, language="en", roster=None):
    if not CRISIS.search(question):
        return None
    now, reps = CRISIS_WORDS.get(language, CRISIS_WORDS["en"])
    group = next((g for g in page(roster)["groups"] if g["key"] == "eap"),
                 None) if roster else None
    return now + (f"\n\n{reps}\n\n" + "\n".join(
        line(p) for p in group["people"]) if group else "")
