import pytest

from app.understand import spot


@pytest.mark.parametrize("check,yes,no", [
    (spot.is_someone_else,
     ["hi i am Priya's husband", "I'm her brother", "I'm Rahul, her brother", "this is Rahul her brother", "this is his wife", "main Priya ka pati bol raha hoon", "also from Dellivery audit team", "I'm from the police",
      "मैं प्रिया का भाई हूँ", "naan Priya oda husband"],
     ["my husband is at home", "I'm back from the bank", "I am at her mother's house", "main ghar pe nahi tha bhai", "is this from the dellivery team?", "this is my wife's order"]),
    (spot.only_says_bye, ["ok bye", "bye bye", "ओके बाई", "chalo bye take care", "seri bye"], ["ok", "yes bye the evening", "bye the way send it", "ok"]),
    (spot.wants_our_help, ["so help me then", "please help", "madad karo", "मदद करो"], ["I need help from a person", "help me talk to someone", "kisi se madad chahiye", "call me"]),
    (spot.asks_why_we_write,
     ["why are you here", "what do you want? why are you messaeging me?", "why are you still here, your job is done?", "kyu pareshan kr rhe ho?", "aap mujhe message kyun kar rahe ho?", "edhuku msg panra?"],
     ["why did it fail", "why is it late", "are you there?", "kyun nahi aaya"]),
    (spot.asks_what_is_the_matter, ["wht is the matter? tell me fast", "what happened?", "kya baat hai", "enna aachu bro?", "क्या हुआ"],
     ["what happened to my refund", "kya hua mere paise ka", "what is the amount"]),
    (spot.has_no_landmark, ["there is no landmark nearby", "no nearby landmark", "koi landmark nahi hai", "Mumbai 400050, no landmark, leave it"], ["no, landmark is SBI ATM", "landmark Garuda Mall"]),
    (spot.prefers_cash, ["no cash is fine, tomorrow evening", "cash hi theek hai", "I'll pay cash", "नहीं कैश ही ठीक है"], ["I don't have cash", "no cash", "cash nahi hai", "is cash ok?"]),
    (spot.wants_other_product, ["எனக்கு வேற சைஸ் வேணும்", "Can you send size L instead of M?", "wrong colour, send blue", "doosra colour bhej do"], ["send me the bill", "another day"]),
    (spot.is_in_a_hurry, ["tell me fast", "come to the point", "jaldi bolo", "जल्दी बताओ", "seekiram sollu"], ["come fast", "deliver it quickly", "jaldi bhej do", "tell me the day"]),
    (spot.asks_about_returns, ["what if I have to return it", "what is the process for returning it", "return kaise karu?", "return eppadi panradhu?", "वापस कैसे करूँ?"],
     ["I want to return it", "return it", "wapas bhej do", "when will he return to my area?", "how do I pay?"]),
    (spot.only_says_they_have_a_question, ["acha ek baat batao", "I have a question", "can I ask something?", "oru kelvi", "एक सवाल है"],
     ["ek baat batao, kab aayega?", "I have a question about the price", "tell me one thing, who are you?"]),
    (spot.only_a_name, ["I'm Tanmay", "First of all I'm divya", "actually my name is Rahul"], ["I'm busy", "wait I'm driving", "sorry I'm late"]),
])
def test_our_code_recognises_it(check, yes, no):
    assert [t for t in yes if not check(t)] == [] and [t for t in no if check(t)] == []
