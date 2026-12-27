"""Prepared first messages. No LLM is involved, so no customer details leave us.

The reason code picks the chat. The courier's remark only adds detail, and only when it
fits that reason, because remarks can be wrong. Rules for the wording: no parcel number,
no address, no mention of how to opt out, and never blame the customer.
"""
from .models import Ndr

# "tanglish" is Tamil in English letters, as "hinglish" is for Hindi
LANGUAGES = ("en", "hi", "hinglish", "ta", "tanglish")

KNOWN_REASONS = {
    "CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "ADDRESS_ISSUE",
    "COD_NOT_READY", "CUSTOMER_REFUSED",
}

# (reason, remark) -> a more exact "what happened" line than the reason's general one
REMARK_DETAIL = {
    ("ADDRESS_ISSUE", "Pincode mismatch"): "address_pincode",
    ("ADDRESS_ISSUE", "Address incomplete, house number missing"): "address_house",
    ("ADDRESS_ISSUE", "Could not locate, landmark needed"): "address_landmark",
    ("CUSTOMER_REFUSED", "Customer says not ordered"): "not_ordered",
}

TEXT = {
    "en": {
        "greeting": "Hi {name}, this is Dellivery, about your {order} order.",
        "greeting_no_name": "Hi, this is Dellivery, about your {order} order.",
        "CUSTOMER_NOT_REACHABLE": "Our courier couldn't reach you, so the delivery wasn't completed.",
        "FUTURE_DELIVERY_REQUESTED": "Our courier noted that you'd like it delivered on another day.",
        "ADDRESS_ISSUE": "We couldn't deliver it because there was a problem with the address.",
        "address_pincode": "We couldn't deliver it because the pincode doesn't seem to match your address.",
        "address_house": "We couldn't deliver it because the house number is missing from your address.",
        "address_landmark": "We couldn't deliver it because our courier couldn't find your address.",
        "COD_NOT_READY": "We couldn't complete the delivery because the cash payment wasn't ready.",
        "CUSTOMER_REFUSED": "Our courier noted that the parcel wasn't accepted.",
        "not_ordered": "Our courier noted that you didn't order this.",
        "UNKNOWN": "We couldn't complete the delivery.",
        "ask_slot": "Which day suits you, and what time: morning, afternoon or evening? "
                    "We can deliver within the next 3 days, except Sunday.",
        "ask_address": "Please send your correct address with:\n"
                       "1. House or flat number, and street or area\n"
                       "2. A nearby landmark\n"
                       "3. 6-digit pincode",
        "ask_payment": "Would you like to pay online instead, or keep the cash ready for another delivery?",
        "ask_keep": "Do you still want it delivered, or should we return it?",
        "ask_open": "Do you still want this order, or is there anything we should know?",
    },
    "hi": {
        "greeting": "नमस्ते {name}, यह Dellivery है, आपके {order} ऑर्डर के बारे में।",
        "greeting_no_name": "नमस्ते, यह Dellivery है, आपके {order} ऑर्डर के बारे में।",
        "CUSTOMER_NOT_REACHABLE": "हमारे कूरियर का आपसे संपर्क नहीं हो पाया, इसलिए डिलीवरी पूरी नहीं हो सकी।",
        "FUTURE_DELIVERY_REQUESTED": "हमारे कूरियर ने बताया कि आप डिलीवरी किसी और दिन चाहते हैं।",
        "ADDRESS_ISSUE": "पते में कुछ दिक्कत होने की वजह से डिलीवरी नहीं हो सकी।",
        "address_pincode": "डिलीवरी नहीं हो सकी, क्योंकि पिनकोड आपके पते से मेल नहीं खा रहा है।",
        "address_house": "डिलीवरी नहीं हो सकी, क्योंकि आपके पते में मकान नंबर नहीं है।",
        "address_landmark": "डिलीवरी नहीं हो सकी, क्योंकि हमारे कूरियर को आपका पता नहीं मिला।",
        "COD_NOT_READY": "नकद भुगतान तैयार न होने की वजह से डिलीवरी पूरी नहीं हो सकी।",
        "CUSTOMER_REFUSED": "हमारे कूरियर ने बताया कि पार्सल स्वीकार नहीं किया गया।",
        "not_ordered": "हमारे कूरियर ने बताया कि आपने यह ऑर्डर नहीं किया था।",
        "UNKNOWN": "हम डिलीवरी पूरी नहीं कर सके।",
        "ask_slot": "आपके लिए कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम? "
                    "हम अगले 3 दिनों में डिलीवरी कर सकते हैं, रविवार को छोड़कर।",
        "ask_address": "कृपया अपना सही पता भेजें:\n"
                       "1. मकान या फ्लैट नंबर, और गली या इलाका\n"
                       "2. पास का कोई लैंडमार्क\n"
                       "3. 6 अंकों का पिनकोड",
        "ask_payment": "क्या आप ऑनलाइन भुगतान करना चाहेंगे, या अगली डिलीवरी के लिए नकद तैयार रखेंगे?",
        "ask_keep": "क्या आपको यह अब भी चाहिए, या हम इसे वापस भेज दें?",
        "ask_open": "क्या आपको यह ऑर्डर अब भी चाहिए, या आप हमें कुछ बताना चाहेंगे?",
    },
    "hinglish": {
        "greeting": "Namaste {name}, yeh Dellivery hai, aapke {order} order ke baare mein.",
        "greeting_no_name": "Namaste, yeh Dellivery hai, aapke {order} order ke baare mein.",
        "CUSTOMER_NOT_REACHABLE": "Hamare courier ka aapse contact nahi ho paya, isliye delivery poori nahi ho saki.",
        "FUTURE_DELIVERY_REQUESTED": "Hamare courier ne bataya ki aap delivery kisi aur din chahte hain.",
        "ADDRESS_ISSUE": "Address mein kuch problem thi, isliye delivery nahi ho saki.",
        "address_pincode": "Delivery nahi ho saki, kyunki pincode aapke address se match nahi kar raha.",
        "address_house": "Delivery nahi ho saki, kyunki aapke address mein house number nahi hai.",
        "address_landmark": "Delivery nahi ho saki, kyunki hamare courier ko aapka address nahi mila.",
        "COD_NOT_READY": "Cash payment ready nahi tha, isliye delivery poori nahi ho saki.",
        "CUSTOMER_REFUSED": "Hamare courier ne bataya ki parcel accept nahi kiya gaya.",
        "not_ordered": "Hamare courier ne bataya ki aapne yeh order nahi kiya tha.",
        "UNKNOWN": "Hum delivery poori nahi kar sake.",
        "ask_slot": "Aapke liye kaunsa din aur time theek rahega: subah, dopahar ya shaam? "
                    "Hum agle 3 din mein deliver kar sakte hain, Sunday chhodkar.",
        "ask_address": "Please apna sahi address bhejiye:\n"
                       "1. House ya flat number, aur gali ya area\n"
                       "2. Paas ka koi landmark\n"
                       "3. 6 digit ka pincode",
        "ask_payment": "Kya aap online payment karna chahenge, ya agli delivery ke liye cash ready rakhenge?",
        "ask_keep": "Kya aapko yeh ab bhi chahiye, ya hum ise wapas bhej dein?",
        "ask_open": "Kya aapko yeh order ab bhi chahiye, ya aap humein kuch batana chahenge?",
    },
    "ta": {
        "greeting": "வணக்கம் {name}, இது Dellivery. உங்கள் {order} ஆர்டர் பற்றிய செய்தி.",
        "greeting_no_name": "வணக்கம், இது Dellivery. உங்கள் {order} ஆர்டர் பற்றிய செய்தி.",
        "CUSTOMER_NOT_REACHABLE": "எங்கள் கூரியரால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை, அதனால் டெலிவரி முடியவில்லை.",
        "FUTURE_DELIVERY_REQUESTED": "நீங்கள் வேறொரு நாளில் டெலிவரி கேட்டதாக எங்கள் கூரியர் தெரிவித்தார்.",
        "ADDRESS_ISSUE": "முகவரியில் ஒரு சிக்கல் இருந்ததால் டெலிவரி செய்ய முடியவில்லை.",
        "address_pincode": "பின்கோடு உங்கள் முகவரியுடன் பொருந்தாததால் டெலிவரி செய்ய முடியவில்லை.",
        "address_house": "உங்கள் முகவரியில் வீட்டு எண் இல்லாததால் டெலிவரி செய்ய முடியவில்லை.",
        "address_landmark": "எங்கள் கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியாததால் டெலிவரி செய்ய முடியவில்லை.",
        "COD_NOT_READY": "பணம் தயாராக இல்லாததால் டெலிவரியை முடிக்க முடியவில்லை.",
        "CUSTOMER_REFUSED": "பார்சல் ஏற்றுக்கொள்ளப்படவில்லை என்று எங்கள் கூரியர் தெரிவித்தார்.",
        "not_ordered": "நீங்கள் இதை ஆர்டர் செய்யவில்லை என்று எங்கள் கூரியர் தெரிவித்தார்.",
        "UNKNOWN": "எங்களால் டெலிவரியை முடிக்க முடியவில்லை.",
        "ask_slot": "உங்களுக்கு எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்: காலை, மதியம் அல்லது மாலை? "
                    "ஞாயிற்றுக்கிழமை தவிர, அடுத்த 3 நாட்களுக்குள் டெலிவரி செய்யலாம்.",
        "ask_address": "உங்கள் சரியான முகவரியை அனுப்புங்கள்:\n"
                       "1. வீடு அல்லது பிளாட் எண், தெரு அல்லது பகுதி\n"
                       "2. அருகிலுள்ள அடையாளம் (landmark)\n"
                       "3. 6 இலக்க பின்கோடு",
        "ask_payment": "ஆன்லைனில் பணம் செலுத்த விரும்புகிறீர்களா, அல்லது அடுத்த டெலிவரிக்கு பணத்தைத் தயாராக வைத்திருப்பீர்களா?",
        "ask_keep": "இது உங்களுக்கு இன்னும் வேண்டுமா, அல்லது திருப்பி அனுப்பலாமா?",
        "ask_open": "இந்த ஆர்டர் உங்களுக்கு இன்னும் வேண்டுமா, அல்லது எங்களிடம் ஏதாவது சொல்ல விரும்புகிறீர்களா?",
    },
    "tanglish": {
        "greeting": "Vanakkam {name}, idhu Dellivery, unga {order} order pathi.",
        "greeting_no_name": "Vanakkam, idhu Dellivery, unga {order} order pathi.",
        "CUSTOMER_NOT_REACHABLE": "Enga courier-ala ungala contact panna mudiyala, adhanaala delivery mudiyala.",
        "FUTURE_DELIVERY_REQUESTED": "Neenga vera oru naal delivery venum-nu kettadha enga courier sonnaanga.",
        "ADDRESS_ISSUE": "Address-la oru problem irundhadhaala deliver panna mudiyala.",
        "address_pincode": "Pincode unga address-oda match aagala, adhanaala deliver panna mudiyala.",
        "address_house": "Unga address-la veetu number illa, adhanaala deliver panna mudiyala.",
        "address_landmark": "Enga courier-ala unga address-a kandupidikka mudiyala, adhanaala deliver panna mudiyala.",
        "COD_NOT_READY": "Cash payment ready-a illa, adhanaala delivery mudiyala.",
        "CUSTOMER_REFUSED": "Parcel-a vaangala-nu enga courier sonnaanga.",
        "not_ordered": "Neenga indha order pannala-nu enga courier sonnaanga.",
        "UNKNOWN": "Engalala delivery-a mudikka mudiyala.",
        "ask_slot": "Ungalukku endha naal, endha time vasadhi: kaalai, madhiyam illa maalai? Adutha 3 naalukulla deliver pannuvom, Sunday thavira.",
        "ask_address": "Unga sariyaana address anuppunga:\n1. Veedu illa flat number, theru illa area\n2. Pakkathula oru landmark\n3. 6 digit pincode",
        "ask_payment": "Online-la pay panreengala, illa adutha delivery-ku cash ready-a vachirupeengala?",
        "ask_keep": "Idhu ungalukku innum venuma, illa thiruppi anuppidalaama?",
        "ask_open": "Indha order ungalukku innum venuma, illa engalukku edhaavadhu sollanuma?",
    },
}

QUESTION = {
    "CUSTOMER_NOT_REACHABLE": "ask_slot",
    "FUTURE_DELIVERY_REQUESTED": "ask_slot",
    "ADDRESS_ISSUE": "ask_address",
    "COD_NOT_READY": "ask_payment",
    "CUSTOMER_REFUSED": "ask_keep",
    "UNKNOWN": "ask_open",
}


def choose_language(ndr: Ndr) -> str:
    """The TMS language, or English if none is given. Replies then follow the customer."""
    given = (ndr.language or "").strip().lower()
    return given if given in LANGUAGES else "en"


def order_name(ndr: Ndr) -> str:
    names = ", ".join(str(item["name"]) for item in ndr.items or [] if item.get("name"))
    return f"{ndr.brand} {names}".strip()


def build_first_message(ndr: Ndr, language: str) -> str:
    text = TEXT[language]
    reason = ndr.reason_code if ndr.reason_code in KNOWN_REASONS else "UNKNOWN"
    detail = REMARK_DETAIL.get((reason, ndr.courier_remark), reason)

    order = order_name(ndr)
    first_name = next(iter((ndr.customer_name or "").split()), "")
    if first_name:
        greeting = text["greeting"].format(name=first_name, order=order)
    else:
        greeting = text["greeting_no_name"].format(order=order)
    return "\n\n".join([greeting, text[detail], text[QUESTION[reason]]])
