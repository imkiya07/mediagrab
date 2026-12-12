"""Template/spintax content generator for MediaGrab.

No external AI API. Variation comes from a seeded RNG shuffling independent
pools (hooks, title frames, CTAs, emoji sets, hashtag mixes, benefit order),
so every Regenerate click yields genuinely different combinations.
"""
import random

# ---------------------------------------------------------------------------
# English pools
# ---------------------------------------------------------------------------

EN_HOOKS = [
    "Stop scrolling — this one is worth it",
    "You didn't know you needed this",
    "The gadget everyone's talking about",
    "Small price, big upgrade",
    "This makes everyday life so much easier",
    "POV: you finally found the perfect one",
    "Why pay more for the same thing?",
    "Our best seller is back",
    "This sold out last time — it's back",
    "The upgrade your home deserves",
]

EN_TITLE_FRAMES = [
    "{hook}! {name} — Only {price}",
    "{name} | {benefit1} | Just {price}",
    "{hook} 🔥 {name} for {price}",
    "{name} — {benefit1}, {benefit2} | {price}",
    "✨ {name} ✨ {benefit1} — {price}",
    "{name} ({benefit1}) — Now {price}",
    "Must-Have: {name} | {benefit1} | {price}",
    "{hook}: {name} at {price}",
    "{name} — Loved by Happy Customers | {price}",
    "Get the {name} Everyone Wants — {price}",
]

EN_CAPTION_OPENERS = [
    "Say hello to your new favourite find 👋",
    "We found something you're going to love",
    "Upgrade your day in one click",
    "Here's the one everyone's been asking about",
    "New arrival alert 🚨",
    "This little thing makes a BIG difference",
]

EN_CAPTION_MIDDLES = [
    "Why you'll love it:",
    "Here's what makes it special:",
    "Top reasons to grab yours:",
    "Check this out:",
]

EN_CTAS = {
    "facebook": [
        "👉 Tap Shop Now before it's gone!",
        "🛒 Order yours today — link in the comments!",
        "💬 Comment 'WANT' and we'll send you the link!",
        "📩 Message us to order — cash on delivery available!",
        "👉 Click the link to grab yours now!",
    ],
    "tiktok": [
        "🛒 Tap the link in bio to get yours!",
        "👉 Link in bio — go go go!",
        "🏃 Run, don't walk — link in bio!",
        "✨ Link in bio before it sells out again!",
    ],
    "instagram": [
        "🛒 Link in bio to shop!",
        "📩 DM us 'SHOP' to order yours!",
        "👉 Tap the link in bio before it's gone!",
        "💕 Link in bio, lovelies!",
    ],
    "youtube": [
        "🛒 Link in the description to get yours!",
        "👉 Check the pinned comment for the order link!",
        "🔗 Product link is in the description below!",
    ],
}

EN_BENEFIT_PREFIX = ["✅", "✔️", "⭐", "💡", "🔹", "👉"]

EN_CLOSERS = [
    "Free shipping on every order 🚚",
    "30-day easy returns, no questions asked",
    "Ships fast from the USA 🇺🇸",
    "Quality checked before dispatch ✔️",
    "Limited stock — order soon!",
]

EN_HASHTAG_POOL = [
    "#musthave", "#tiktokmademebuyit", "#amazonfinds", "#gadgets",
    "#homeessentials", "#kitchenhacks", "#lifehack", "#smallbusiness",
    "#shoplocal", "#viralproducts", "#homegadgets", "#kitchengadgets",
    "#cleaninghacks", "#organizedhome", "#giftideas", "#dealoftheday",
    "#onlineshopping", "#trendingnow", "#usa", "#shopnow",
]

EN_TONES = {
    "excited": {"openers": ["OMG 😍", "WOW 🤩", "YESSS 🙌", "Obsessed!! 😍"], "bang": "!!"},
    "friendly": {"openers": ["Hey friends 💛", "Hi everyone 👋", "Good news 🙂"], "bang": "!"},
    "professional": {"openers": ["Introducing", "Now available:", "New in store:"], "bang": "."},
    "urgent": {"openers": ["⚠️ Hurry!", "⏰ Limited time!", "🔥 Selling fast!"], "bang": "!"},
}

# ---------------------------------------------------------------------------
# Bengali pools
# ---------------------------------------------------------------------------

BN_HOOKS = [
    "থামুন — এটা আপনার কাজে লাগবেই",
    "এতদিন এটা কোথায় ছিল!",
    "সবার পছন্দের সেই পণ্যটি",
    "কম দামে বড় সুবিধা",
    "প্রতিদিনের জীবন হবে আরও সহজ",
    "একবার ব্যবহার করলেই বুঝবেন",
    "বেশি দাম দিয়ে কেন কিনবেন?",
    "আমাদের বেস্ট সেলার আবার এসেছে",
    "আগেরবার স্টক শেষ হয়ে গিয়েছিল — আবার এসেছে",
    "আপনার ঘরের জন্য পারফেক্ট আপগ্রেড",
]

BN_TITLE_FRAMES = [
    "{hook}! {name} — মাত্র {price}",
    "{name} | {benefit1} | মাত্র {price}",
    "{hook} 🔥 {name} মাত্র {price}",
    "{name} — {benefit1}, {benefit2} | {price}",
    "✨ {name} ✨ {benefit1} — {price}",
    "{name} ({benefit1}) — এখন {price}",
    "অবশ্যই লাগবে: {name} | {benefit1} | {price}",
    "{hook}: {name} মাত্র {price}",
    "{name} — সবার পছন্দ | {price}",
    "সবার চাওয়া {name} পেয়ে যান — {price}",
]

BN_CAPTION_OPENERS = [
    "আপনার নতুন পছন্দের জিনিসটা দেখুন 👋",
    "আপনার জন্য দারুণ একটা জিনিস এনেছি",
    "এক ক্লিকেই বদলে যাবে আপনার প্রতিদিন",
    "সবাই যেটা খুঁজছিল, সেটাই এটা",
    "নতুন এসেছে 🚨",
    "ছোট্ট এই জিনিসটা কিন্তু কাজে অনেক বড়",
]

BN_CAPTION_MIDDLES = [
    "কেন পছন্দ হবে:",
    "এর বিশেষত্বগুলো দেখুন:",
    "নেয়ার সেরা কারণগুলো:",
    "দেখুন তো:",
]

BN_CTAS = {
    "facebook": [
        "👉 অর্ডার করতে ইনবক্স করুন!",
        "🛒 এখনই অর্ডার করুন — ক্যাশ অন ডেলিভারি সুবিধা আছে!",
        "💬 কমেন্টে 'নিব' লিখুন, আমরা লিংক পাঠিয়ে দেব!",
        "📩 অর্ডার করতে মেসেজ করুন!",
        "👉 স্টক শেষ হওয়ার আগেই অর্ডার করুন!",
    ],
    "tiktok": [
        "🛒 অর্ডার করতে বায়োর লিংকে যান!",
        "👉 লিংক বায়োতে — দেরি করবেন না!",
        "🏃 স্টক শেষ হওয়ার আগেই নিন — লিংক বায়োতে!",
        "✨ বায়োর লিংক থেকে অর্ডার করুন!",
    ],
    "instagram": [
        "🛒 কিনতে বায়োর লিংকে যান!",
        "📩 অর্ডার করতে 'SHOP' লিখে DM করুন!",
        "👉 বায়োর লিংকে ক্লিক করুন, স্টক সীমিত!",
        "💕 বায়োতে লিংক দেওয়া আছে!",
    ],
    "youtube": [
        "🛒 অর্ডার লিংক ডেসক্রিপশনে দেওয়া আছে!",
        "👉 পিন করা কমেন্টে অর্ডারের লিংক পাবেন!",
        "🔗 পণ্যের লিংক নিচে ডেসক্রিপশনে!",
    ],
}

BN_BENEFIT_PREFIX = ["✅", "✔️", "⭐", "💡", "🔹", "👉"]

BN_CLOSERS = [
    "সারা দেশে হোম ডেলিভারি 🚚",
    "ক্যাশ অন ডেলিভারি সুবিধা",
    "পণ্য হাতে পেয়ে মূল্য পরিশোধ করুন",
    "অর্ডার করলেই দ্রুত ডেলিভারি ✔️",
    "স্টক সীমিত — তাড়াতাড়ি অর্ডার করুন!",
]

BN_HASHTAG_POOL = [
    "#অনলাইনশপিং", "#বাংলাদেশ", "#ঢাকা", "#ক্যাশঅনডেলিভারি",
    "#ঘরেরজিনিস", "#রান্নাঘর", "#অফার", "#ডিসকাউন্ট",
    "#onlineshopping", "#bangladesh", "#dhaka", "#cashondelivery",
    "#musthave", "#gadgets", "#homeessentials", "#viralproducts",
    "#giftideas", "#shoplocal", "#trendingnow", "#dealoftheday",
]

BN_TONES = {
    "excited": {"openers": ["ওয়াও 😍", "দারুণ খবর 🤩", "অবিশ্বাস্য 🙌"], "bang": "!!"},
    "friendly": {"openers": ["আসসালামু আলাইকুম 💛", "হ্যালো সবাই 👋", "সুখবর 🙂"], "bang": "!"},
    "professional": {"openers": ["নতুন পণ্য:", "এবারের সংগ্রহে:", "এখন পাওয়া যাচ্ছে:"], "bang": "।"},
    "urgent": {"openers": ["⚠️ তাড়াতাড়ি করুন!", "⏰ সীমিত সময়ের অফার!", "🔥 স্টক শেষের পথে!"], "bang": "!"},
}

POOLS = {
    "en": dict(hooks=EN_HOOKS, titles=EN_TITLE_FRAMES, openers=EN_CAPTION_OPENERS,
               middles=EN_CAPTION_MIDDLES, ctas=EN_CTAS, prefix=EN_BENEFIT_PREFIX,
               closers=EN_CLOSERS, hashtags=EN_HASHTAG_POOL, tones=EN_TONES),
    "bn": dict(hooks=BN_HOOKS, titles=BN_TITLE_FRAMES, openers=BN_CAPTION_OPENERS,
               middles=BN_CAPTION_MIDDLES, ctas=BN_CTAS, prefix=BN_BENEFIT_PREFIX,
               closers=BN_CLOSERS, hashtags=BN_HASHTAG_POOL, tones=BN_TONES),
}

PLATFORMS = ("facebook", "tiktok", "instagram", "youtube")
HASHTAG_COUNTS = {"facebook": 5, "tiktok": 6, "instagram": 12, "youtube": 4}

EN_DESC_FRAMES = [
    "Meet the {name} — designed to make your day easier. {b_sentence} At just {price}, it's the smart, affordable upgrade you've been looking for.",
    "Looking for a better way? The {name} is here. {b_sentence} Get yours today for only {price}.",
    "The {name} does the hard work for you. {b_sentence} Order now at {price} — you won't want to go back.",
]
BN_DESC_FRAMES = [
    "পরিচিত হোন {name}-এর সাথে — আপনার প্রতিদিন সহজ করার জন্যই তৈরি। {b_sentence} মাত্র {price} পেয়ে যান এই দারুণ পণ্যটি।",
    "সহজ সমাধান খুঁজছেন? {name} আপনার জন্যই। {b_sentence} আজই অর্ডার করুন মাত্র {price}।",
    "{name} আপনার কঠিন কাজটা সহজ করে দেবে। {b_sentence} এখনই অর্ডার করুন মাত্র {price}।",
]
EN_DESC_JOIN = ["It features ", "You get ", "Enjoy "]
BN_DESC_JOIN = ["এর সুবিধা: ", "যা যা পাচ্ছেন: ", "বৈশিষ্ট্য: "]


def _split_benefits(raw: str):
    parts = [p.strip() for p in (raw or "").replace("\n", ",").split(",")]
    return [p for p in parts if p]


def generate(name: str, price: str = "", benefits: str = "",
             platform: str = "facebook", language: str = "en",
             tone: str = "friendly", seed: int | None = None) -> dict:
    """Generate titles, caption, description and hashtags.

    ``seed`` — pass a fresh random seed per Regenerate click; identical
    seeds reproduce identical output (used by tests).
    """
    rng = random.Random(seed)
    lang = "bn" if str(language).lower().startswith("b") else "en"
    pool = POOLS[lang]
    platform = platform if platform in PLATFORMS else "facebook"
    tone_key = tone if tone in pool["tones"] else "friendly"
    tone_cfg = pool["tones"][tone_key]

    name = (name or "").strip() or ("Amazing Product" if lang == "en" else "দারুণ পণ্য")
    price = (price or "").strip() or ("a great price" if lang == "en" else "সেরা দামে")
    bens = _split_benefits(benefits) or (
        ["Premium quality", "Easy to use", "Great value"] if lang == "en"
        else ["প্রিমিয়াম কোয়ালিটি", "ব্যবহারে সহজ", "সেরা দামে সেরা মান"]
    )
    shuffled_bens = bens[:]
    rng.shuffle(shuffled_bens)
    b1 = shuffled_bens[0]
    b2 = shuffled_bens[1] if len(shuffled_bens) > 1 else b1

    # --- titles: 5 distinct variants -------------------------------------
    frames = pool["titles"][:]
    rng.shuffle(frames)
    hooks = pool["hooks"][:]
    rng.shuffle(hooks)
    titles = []
    for i in range(5):
        frame = frames[i % len(frames)]
        hook = hooks[i % len(hooks)]
        t = frame.format(hook=hook, name=name, price=price, benefit1=b1, benefit2=b2)
        titles.append(t)

    # --- caption ------------------------------------------------------------
    opener = rng.choice(pool["openers"])
    tone_opener = rng.choice(tone_cfg["openers"])
    middle = rng.choice(pool["middles"])
    prefix = rng.choice(pool["prefix"])
    cta = rng.choice(pool["ctas"][platform])
    closer = rng.choice(pool["closers"])
    lines = [
        f"{tone_opener} {opener}",
        "",
        f"{name} — {price}",
        "",
        middle,
    ]
    for b in shuffled_bens:
        lines.append(f"{prefix} {b}")
    lines += ["", closer, cta]
    caption = "\n".join(lines)

    # --- description --------------------------------------------------------
    if lang == "en":
        b_sentence = rng.choice(EN_DESC_JOIN) + ", ".join(b.lower() for b in shuffled_bens) + "."
        desc = rng.choice(EN_DESC_FRAMES).format(name=name, price=price, b_sentence=b_sentence)
    else:
        b_sentence = rng.choice(BN_DESC_JOIN) + ", ".join(shuffled_bens) + "।"
        desc = rng.choice(BN_DESC_FRAMES).format(name=name, price=price, b_sentence=b_sentence)
    description = desc + " " + cta

    # --- hashtags -----------------------------------------------------------
    pool_tags = pool["hashtags"][:]
    rng.shuffle(pool_tags)
    count = HASHTAG_COUNTS[platform]
    name_tag = "#" + "".join(w for w in name.split() if w.isalnum())[:30]
    tags = pool_tags[:count]
    if name_tag and name_tag.lower() not in [t.lower() for t in tags]:
        tags = [name_tag] + tags[:count - 1] if count > 1 else tags
    hashtags = " ".join(tags)

    return {
        "titles": titles,
        "caption": caption,
        "description": description,
        "hashtags": hashtags,
        "platform": platform,
        "language": lang,
        "tone": tone_key,
    }
