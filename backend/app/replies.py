"""Prepared replies. Our code fills in the details, so the LLM never sees them."""
from datetime import date, timedelta, timezone

from .ask import SLOT_NAMES, day_name
from .first_messages import KNOWN_REASONS, QUESTION, REMARK_DETAIL, TEXT, order_name
from .models import Ndr, as_utc

IST = timezone(timedelta(hours=5, minutes=30))

REPLIES = {
    "en": {
        "opted_out": "Okay, we won't message you again about any of your deliveries.",
        "which_order": "It's your {order} order.",
        "amount_cod": "It's {amount}, cash on delivery.",
        "amount_other": "The order amount is {amount}.",
        "when_attempted": "Our last delivery attempt was on {when}.",
        "address_on_file": "The address we have is: {address}.",
        "parcel_number": "Your parcel number is {awb}.",
        "when_delivery": "A new delivery hasn't been booked yet.",
        "delivery_planned": "Your delivery is planned for {day}, {slot}.",
        "who_are_you": "I'm Dellivery's automated assistant, here to help with this delivery.",
        "returns": "If you don't want it, I can return it now, before it's delivered. It goes back to {brand}, and you don't need to do anything. After delivery I can't arrange a return here, so please ask {brand}.",
        "other": "Sorry, I don't have that information, so I've asked our team. They will reply here.",
        "other_again": "I've passed that to our team too. They will reply here.",
        "person": "Sure, I've asked a team member to help. They will reply here.",
        "wrong_person": "Sorry for the trouble. A team member will look into this.",
        "llm_down": "Sorry, I'm having a problem right now, so our team will help you here.",
        "languages": "Sorry, I can reply only in English, Hindi, Hinglish or Tamil. "
                     "If you'd like, I can ask a team member to help.",
    },
    "hi": {
        "opted_out": "ठीक है, हम आपकी किसी भी डिलीवरी के बारे में आपको फिर मैसेज नहीं करेंगे।",
        "which_order": "यह आपका {order} ऑर्डर है।",
        "amount_cod": "राशि {amount} है, जो डिलीवरी के समय नकद देनी है।",
        "amount_other": "ऑर्डर की राशि {amount} है।",
        "when_attempted": "हमने पिछली बार {when} को डिलीवरी की कोशिश की थी।",
        "address_on_file": "हमारे पास यह पता है: {address}।",
        "parcel_number": "आपका पार्सल नंबर {awb} है।",
        "when_delivery": "नई डिलीवरी अभी बुक नहीं हुई है।",
        "delivery_planned": "आपकी डिलीवरी {day}, {slot} को तय है।",
        "who_are_you": "मैं Dellivery का ऑटोमेटेड असिस्टेंट हूँ और इस डिलीवरी में आपकी मदद के लिए हूँ।",
        "returns": "अगर आपको यह नहीं चाहिए, तो मैं इसे डिलीवरी से पहले अभी वापस भेज सकता हूँ। यह {brand} के पास लौट जाएगा और आपको कुछ नहीं करना होगा। डिलीवरी के बाद मैं यहाँ से रिटर्न नहीं करा सकता, इसलिए कृपया {brand} से पूछें।",
        "other": "माफ़ कीजिए, मेरे पास यह जानकारी नहीं है, इसलिए मैंने हमारी टीम से पूछा है। वे यहीं जवाब देंगे।",
        "other_again": "यह भी मैंने हमारी टीम को बता दिया है। वे यहीं जवाब देंगे।",
        "person": "ठीक है, मैंने हमारी टीम से मदद के लिए कहा है। वे यहीं जवाब देंगे।",
        "wrong_person": "परेशानी के लिए माफ़ी चाहते हैं। हमारी टीम इसे देखेगी।",
        "llm_down": "माफ़ कीजिए, अभी मुझे कुछ दिक्कत आ रही है, इसलिए हमारी टीम यहीं आपकी मदद करेगी।",
    },
    "hinglish": {
        "opted_out": "Theek hai, hum aapki kisi bhi delivery ke baare mein aapko phir message nahi karenge.",
        "which_order": "Yeh aapka {order} order hai.",
        "amount_cod": "Amount {amount} hai, jo delivery ke time cash dena hai.",
        "amount_other": "Order ka amount {amount} hai.",
        "when_attempted": "Humne pichhli baar {when} ko delivery ki koshish ki thi.",
        "address_on_file": "Hamare paas yeh address hai: {address}.",
        "parcel_number": "Aapka parcel number {awb} hai.",
        "when_delivery": "Nayi delivery abhi book nahi hui hai.",
        "delivery_planned": "Aapki delivery {day}, {slot} ko tay hai.",
        "who_are_you": "Main Dellivery ka automated assistant hoon, aur is delivery mein aapki madad ke liye hoon.",
        "returns": "Agar aapko yeh nahi chahiye, toh main ise delivery se pehle abhi return kar sakta hoon. Yeh {brand} ke paas wapas jayega aur aapko kuch nahi karna hoga. Delivery ke baad main yahan se return nahi kara sakta, isliye please {brand} se poochiye.",
        "other": "Sorry, mere paas yeh jaankari nahi hai, isliye maine hamari team se poocha hai. Woh yahin reply karenge.",
        "other_again": "Yeh bhi maine hamari team ko bata diya hai. Woh yahin reply karenge.",
        "person": "Theek hai, maine hamari team se madad ke liye kaha hai. Woh yahin reply karenge.",
        "wrong_person": "Pareshani ke liye sorry. Hamari team ise dekhegi.",
        "llm_down": "Sorry, abhi mujhe kuch dikkat aa rahi hai, isliye hamari team yahin aapki madad karegi.",
    },
    "ta": {
        "opted_out": "சரி, உங்கள் எந்த டெலிவரி பற்றியும் இனி உங்களுக்கு செய்தி அனுப்ப மாட்டோம்.",
        "which_order": "இது உங்கள் {order} ஆர்டர்.",
        "amount_cod": "தொகை {amount}. டெலிவரியின் போது பணமாகச் செலுத்த வேண்டும்.",
        "amount_other": "ஆர்டர் தொகை {amount}.",
        "when_attempted": "கடைசியாக {when} அன்று டெலிவரி செய்ய முயன்றோம்.",
        "address_on_file": "எங்களிடம் உள்ள முகவரி: {address}.",
        "parcel_number": "உங்கள் பார்சல் எண் {awb}.",
        "when_delivery": "புதிய டெலிவரி இன்னும் பதிவு செய்யப்படவில்லை.",
        "delivery_planned": "உங்கள் டெலிவரி {day}, {slot} திட்டமிடப்பட்டுள்ளது.",
        "who_are_you": "நான் Dellivery-யின் தானியங்கி உதவியாளர். இந்த டெலிவரிக்கு உதவ இருக்கிறேன்.",
        "returns": "உங்களுக்கு இது வேண்டாமென்றால், டெலிவரிக்கு முன் இப்போதே என்னால் திருப்பி அனுப்ப முடியும். அது {brand}-க்குத் திரும்பிச் செல்லும், நீங்கள் எதுவும் செய்ய வேண்டியதில்லை. டெலிவரிக்குப் பிறகு என்னால் இங்கே ரிட்டர்ன் செய்ய முடியாது, {brand}-யிடம் கேளுங்கள்.",
        "other": "மன்னிக்கவும், அந்தத் தகவல் என்னிடம் இல்லை, அதனால் எங்கள் குழுவிடம் கேட்டுள்ளேன். அவர்கள் இங்கேயே பதில் அளிப்பார்கள்.",
        "other_again": "இதையும் எங்கள் குழுவிடம் சொல்லியுள்ளேன். அவர்கள் இங்கேயே பதில் அளிப்பார்கள்.",
        "person": "சரி, எங்கள் குழுவில் ஒருவரிடம் உதவி கேட்டுள்ளேன். அவர் இங்கேயே பதிலளிப்பார்.",
        "wrong_person": "சிரமத்திற்கு மன்னிக்கவும். எங்கள் குழு இதைச் சரிபார்க்கும்.",
        "llm_down": "மன்னிக்கவும், எனக்கு இப்போது ஒரு சிக்கல் உள்ளது. எங்கள் குழு இங்கேயே உங்களுக்கு உதவும்.",
    },
    "tanglish": {
        "opted_out": "Seri, unga endha delivery pathiyum inime ungalukku message anuppa maattom.",
        "which_order": "Idhu unga {order} order.",
        "amount_cod": "Amount {amount}, delivery appo cash-a kudukkanum.",
        "amount_other": "Order amount {amount}.",
        "when_attempted": "Kadaisiya {when} deliver panna try pannom.",
        "address_on_file": "Enga kitta irukkura address: {address}.",
        "parcel_number": "Unga parcel number {awb}.",
        "when_delivery": "Pudhu delivery innum book aagala.",
        "delivery_planned": "Unga delivery {day}, {slot} plan panniyirukku.",
        "who_are_you": "Naan Dellivery-oda automated assistant, indha delivery-ku help panna irukken.",
        "returns": "Ungalukku idhu vendaam-na, delivery-ku munnaadi ippove naan return panna mudiyum. Adhu {brand}-kku thirumba pogum, neenga edhuvum panna vendaam. Delivery-ku apram ennaala inga return panna mudiyadhu, {brand} kitta kelunga.",
        "other": "Sorry, andha details en kitta illa, adhanaala enga team kitta kettirukken. Avanga ingaye reply pannuvaanga.",
        "other_again": "Idhayum enga team kitta sollirukken. Avanga ingaye reply pannuvaanga.",
        "person": "Seri, enga team-la oruthar kitta help kettirukken. Avanga ingaye reply pannuvaanga.",
        "wrong_person": "Siramathukku mannikkavum. Enga team idha paathuppaanga.",
        "llm_down": "Sorry, enakku ippo oru problem irukku, adhanaala enga team ingaye ungalukku help pannuvaanga.",
    },
}


def answer(question: str, ndr: Ndr, language: str, agreed: dict | None = None) -> str:
    text = REPLIES[language]
    if question == "summary":
        return "\n".join(answer(q, ndr, language, agreed) for q in (
            "which_order", "parcel_number", "amount", "address_on_file", "when_delivery"))
    if question == "when_delivery" and agreed and agreed.get("date"):
        return text["delivery_planned"].format(
            day=day_name(date.fromisoformat(agreed["date"]), language),
            slot=SLOT_NAMES[language][agreed["slot"]])
    if question == "why_failed":
        reason = ndr.reason_code if ndr.reason_code in KNOWN_REASONS else "UNKNOWN"
        return TEXT[language][REMARK_DETAIL.get((reason, ndr.courier_remark), reason)]
    if question == "amount":
        question = "amount_cod" if ndr.payment_mode == "COD" else "amount_other"
    amount = f"{ndr.cod_amount:,.2f}".removesuffix(".00")
    saved = ndr.address or {}
    return text[question].format(
        brand=ndr.brand, order=order_name(ndr), amount=f"₹{amount}", awb=ndr.awb,
        when=as_utc(ndr.attempted_at).astimezone(IST).strftime("%d-%m-%Y, %I:%M %p"),
        address=", ".join(str(saved[k]) for k in ("line1", "landmark", "city", "pincode") if saved.get(k)),
    )


def first_question(ndr: Ndr) -> str:
    return QUESTION.get(ndr.reason_code, QUESTION["UNKNOWN"])
