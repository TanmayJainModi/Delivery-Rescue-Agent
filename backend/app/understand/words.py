"""Word lists for hiding addresses.

In a message that looks like it holds an address, any word NOT listed here is treated as
private. So a missing word here means we hide too much, not too little.
"""
from ..cities import NAMES
SAFE = set("""
a able about accept actually address adress addres after again ago agree ahead all already also always am an and
another any anymore anyone anything are around as ask at available away back bad be because been before better between
book both boy bring brother but buy by call called calling came can cancel cannot cant card cash change charge check
cod come comes coming complete confirm contact correct cost could courier customer damaged date day days deliver
delivered delivering delivery details did didnt different discount do does doesnt doing done dont door down drop due
early either else enough evening ever every everyone exact exactly extra family far father fine first for free friday
friend from full gave get getting give given go going gone good got had half happy has have havent he hello help her
here hey hi him his hold holiday home hour hours how hurry husband i if ill im immediately in incorrect instead is
isnt it item items its ive just keep know language last late later leave let like little location long looking lot
make man many may maybe me mean message messages mine minute minutes missed missing mistake mobile monday money month
months more morning most mother move moved msg much must my name need needed neighbour neighbor never new next night no
nobody none noon not nothing now number of off office ok okay old on once one online only open or order ordered orders
other our out outside over package parcel pay paying payment person phone pick place please pls plz possible previous
price problem product proper properly put quick quickly quit ready really reason receive received refund refuse
registered remove reschedule return right same saturday say saying security see send sending sent she shift shifted
should shop since sir madam sister so some someone something soon sorry speak still stop stopped sunday sure take
talk tell than thank thanks that thats the their them then there these they thing think this those thursday time
times to today together told tomorrow tonight too took town travelling traveling tried try tuesday two unable under
understand until up update upi link us use used very wait waiting want wanted was wasnt way we wednesday week
weekend well went were weren what whats when where which who whole why wife will with within without wont work working
works would write written wrong yes yesterday yet you your yours
samjha samjhi samjhe samjho samjhna samjhao samjhaiye samjhaao samajhta samajhti samajha smjha aaunga aaungi aunga aungi jaunga jaungi dunga dungi milunga milungi bataunga bataungi bolunga bolungi hun kaam busy akela akeli soch sochta sochti jaanta jaanti janta janti puch pooch puchh sunta padh dekhta dekhti gya gyi aayi ayi wahin yahin
found find finding searched google bill mila mil gaya yaad
தெரியாது தெரியல தெரியலை தெரியவில்லை ஞாபகம் நினைவில்லை இல்லை இல்ல புரியல புரியலை புரியவில்லை याद पता मालूम समझ
oh ohh hmm hmmm umm ah whenever instead option options choice choices earlier second whichever
afternoon tmrw tmr tom english hindi tamil hinglish bangla bengali marathi telugu kannada malayalam gujarati punjabi
pincode pin code postal zip landmark nearby mistakenly current saved existing updated below following ones
aa aaj aake aana aao aap aapka aapke aapki aapko aaram aata aate aati aaya aaye aayega aayenge ab abhi accha acha
achha achhe agar agla agle agli aisa aise andar ap apna apne apni aur aya aye baad baahar baar baat bahar bahut bajay
baje band bas batana batao bataiye bata bataya bechare behen bejna bejo bekaar bekar bhai bhaiya bhaiyya bheja bhejna
bhejo bhej bhejiye bhejdo bhi bhul bhulo bilkul bol bola bolo bolna bolti bolta bro bta btao chahie chahiye chaiye chahte
chahta chahti chalega chalo change chota chuka chuki dal dalo de degi dekh dekho dekhna dega den dena dene denge
deta dete deti dijiye dikkat din dimaag diya diye do dopahar dopeher dost dusra dusre dusri ek ekdum fir phir gaya gaye
gayi galat galti ghar ghante gussa h ha haa haan haanji han hain hai hamara hamare hame hi ho hoga hogi hogaya hona hone
hota hoti hu hua hui huun hoon hum humara humein humko ise isko iska iske iski isliye itna itne ja jaa jaana jaao jab
jaise jaldi jana jao jata jate jati jayega jaye jhooth ji jisko jo k ka kaafi kab kabhi kaha kahan kaise kaisa kal kam
kar kara karao karbe kardo karke karna karne karni karo karenge karega karegi karta karte karti karu karun karunga
karungi karwa kaun kaunsa ke khatam khud ki kis kisi kitna kitne kiya kiye ko koi kr krdo kro krna kuch kya kyu kyun
kyunki kyoki kripya lagta laga lao le lekar lekin lelo lena lene lenge leta liya liye likha likho lo lunga lungi lu ma
maaf maafi main mai maine mana mat matlab mein me meh mera mere meri mil mila milega milna mile milo mujhe mujhko mummy
papa na naa nahi nahin nai nhi ni nikal nikla paas pass pahle pehle pehla pahunch paisa paise pata pe par per poora pura
pori puri rah raha rahe rahi rahega rahunga rahungi rehne rakh rakho rakhna rahta rehta rehti rehte roz sab sabhi sahi
sab sakta sakte sakti sakte sakunga saman samay samajh sath saath shaam sham shayad shift shuru si sirf so subah
subha sun suno tak tab tarikh tareekh tera tere teri tha thaa the thi theek thik tik thoda thodi thode to toh tu tum tumhara
tumhare tumko turant udhar idhar us usko uska uske uski use ussi wahan waha wahi wala wale wali waale waala wapas wapis
waqt warna wo woh vo voh ya yaar yaha yahan yahi ye yeh yah yaad zaroor zaroorat jarurat zyada jyada raat kripaya
namaste namaskar shukriya dhanyavaad dhanyawad theekhai somvar somwar mangalvar mangalwar budhvar budhwar guruvar
guruwar shukravar shukrawar shanivar shaniwar ravivar raviwar itwar parso parson narso
vaanga vanga naalai nalai maalai malai kaalai kalai madhiyam mathiyam venum vendum vendam venam illa illai irukku enna
naan nan anuppunga aama seri sari inniku innaiku
aamam aamaam aamaa ama amma appa anna akka aana aanaa adha adhan adhu adhaan andha indha idhu idha idhaan ippo ippa
appo appuram apuram aprom enga engal engala enge enakku ennaku ennoda ennai en ena eppo eppadi epdi evlo evvalavu
edhu edhukku endha epo ellam ellaam naanga neenga nenga neengal nee unga ungal ungala ungalukku avanga avar inga inge
ingaye anga ange inime inimey inimel ini innum innaikku innaiki innikku naalaiku naalaikku nalaiku nalaikku marunaal
marunal kaalaila kaalayila kalaila kaalaiyil madhiyaanam madhyanam mathiyanam saayangalam sayangalam saayandhram
sayandhram maalaila raathiri rathiri neram naal nal anuppu anuppuveenga anuppuveengala anuppa anuppadheenga
anuppatheenga anuppidunga anupunga anupu thiruppi thirupi kudunga kudukanum kudukkanum kuduka kudukka kudutha kuduthu
kudupen tharen thaanga vaangikaren vaangikiren vaanganum vaangala vaanguven vandhu vandha vandhaanga varala varuvaanga
varuveenga varum varuma vara varanum vechu vechiruken vachiruken ready irukku iruku irukken iruken irukeenga
irukkeenga iruntha irundha irundhu iruppen irupen irundhen illaya illama illana illenga seringa pannunga panunga panren
pannren panna pannalam pannalaama pannaren panniten pannittu panni pannidunga pannadheenga pannitu mudiyuma mudiyum
mudiyathu mudiyadhu venuma venaam venaa vendaam vena podhum podum romba konjam nalla nallaa thappu thappa sariyana
sariyaana correcta panam kaasu cashaa ketkanum sollunga solunga sollu solla pesunga pesanum pesu yaaru yaar yaru enna
ennanga yen yenda dhaan than thaan mattum kooda kudave maathunga mathunga maathanum maattha maathi velila veliya
velaiku velai oorla ooru oorula aal aalu aalkitta manushan manidhar yaaravadhu yaravadhu yaaravathu yaravathu
oruthar kitta pesa pesalaama pesalama pesuren ku la nu um oru rendu vera nandri vanakkam dhayavu dhayavuseidhu tanglish
""".split()) | set("""
अ अगर अगला अगले अगली अच्छा अच्छे अपना अपने अपनी अब अभी आ आइए आइये आएं आए आएगा आओ आज आना आने आप आपका आपके आपकी आपको आया आये इस
इसका इसके इसको इसे इसलिए इतना उस उसका उसके उसको उसे ऊपर एक ऐसा और ऑनलाइन ऑर्डर आर्डर कब कभी कम कर करता करते करती करना करने
करो करें करूँगा करूंगा करूँगी करूंगी कराओ कल कहाँ कहां का काम कि किया किए कितना कितने किस किसी की कीजिए कीजिये कुछ कृपया के
कैसे कैंसल कैश को कोई कौन कौनसा क्या क्यों क्योंकि गई गए गया गलत ग़लत गलती घंटे घर चाहता चाहती चाहते चाहिए चाहिये छूट छोड़
जब जल्दी जा जाइए जाइये जाए जाएगा जाओ जाना जी जो ठीक डिलीवरी डिलिवरी डिस्काउंट तक तब तारीख तारीख़ तुम तुम्हारा तुम्हें तो था
थे थी थोड़ा दिन दीजिए दीजिये दे देंगे देना देने देर दो दोपहर दोबारा द्वारा धन्यवाद न नंबर नकद नमस्ते नया नये नहीं नही ना नाम
ने पता पते पर परसों परेशान पहले पार्सल पास पिन पिनकोड पिनकोड् पूरा पे पैसे पैसा फिर फ़िर फोन फ़ोन बंद बजे बता बताइए बताओ बहुत
बात बाद बार बाहर बिल्कुल बिलकुल बेकार बोल भाई भी भुगतान भेज भेजना भेजो भेजिए भेजें भेजिये मकान मत मना माफ माफ़ माफी मिल मिला
मुझको मुझे में मेरा मेरी मेरे मैं मैंने मैसेज यह यहाँ यहां या ये रखो रद्द रह रहा रहे रही रहूँगा रहूंगा रात रिटर्न रिफंड लिंक
लिया लिए ले लेना लेकिन लो लोग लूँगा लूंगा वापस वाला वाले वाली वह वहाँ वहां वो शाम सब समय सही साथ सिर्फ सिर्फ़ सुबह से सकता
सकते सकती स्टॉप है हैं हम हमें हमारा हमारे हाँ हां ही हुआ हुई हूँ हूं हो होगा होना लैंडमार्क सोमवार मंगलवार बुधवार गुरुवार
शुक्रवार शनिवार रविवार इतवार हिंदी हिन्दी अंग्रेज़ी अंग्रेजी तमिल संदेश नमस्कार दिया दिए गलतफहमी भैया ज़रा जरा तरफ
""".split()) | set("""
ஆம் ஆமா ஆமாம் இது இதை இந்த இப்போது இப்போ இருக்கிறேன் இருக்கு இருந்து இருப்பேன் இருந்தது இல்லை இல்ல இனி இன்று இன்னும் என் என்
என்ன என்னுடைய என்னிடம் எனக்கு எங்கே எங்கள் எப்போது எப்போ எவ்வளவு ஏன் ஒரு ஆர்டர் ஆன்லைனில் ஆன்லைன் அது அதை அந்த அனுப்பு அனுப்புங்கள்
அனுப்பவும் அனுப்ப அண்ணா உங்கள் உள்ள ஐயா கொடுங்கள் கொடுத்தால் கேஷ் கூரியர் காலை காலையில் சரி சரியான சொல்லுங்கள் செய்யுங்கள்
செய்யவில்லை செய்ய செலுத்தலாமா செலுத்த செலுத்துகிறேன் டெலிவரி தள்ளுபடி தவறு தவறான தவறாக திருப்பி தேதி தயவுசெய்து தொல்லை நன்றி நாளை நாள்
மறுநாள் நான் நாங்கள் நீங்கள் நேரம் பணம் பார்சல் பின்கோடு பின்கோட் பிறகு புதிய போன் மதியம் மணி மணிக்கு மன்னிக்கவும் மற்றும் மாலை
மாலையில் மாற்ற மாற்றுங்கள் முகவரி முகவரியை மீண்டும் யார் ரத்து லிங்க் வணக்கம் வந்து வாருங்கள் வாங்க வாங்குகிறேன் வரும் வருவீர்கள்
வர வீட்டில் வீட்டு எண் வேண்டாம் வேண்டும் வேறு வேலை தமிழ் தமிழில் பேசுங்கள் எடுக்கவில்லை நிறுத்துங்கள் நிறுத்து மெசேஜ் செய்தி திங்கள்
யாராவது ஒருவர் ஒருவரிடம் யாரிடமாவது மனிதர் மனிதரிடம் ஆள் ஆளிடம் ஆள்கிட்ட அதிகாரி அதிகாரியிடம் ஊழியர் ஊழியரிடம்
பேச பேசணும் பேசலாமா பேச்சு கால் பண்ணுங்க பண்ணுங்கள் அழைக்கவும் அழையுங்கள் உதவி சரியாக
செவ்வாய் புதன் வியாழன் வெள்ளி சனி ஞாயிறு அடையாளம் என்று ஆகும் ஆகிறது முடியும் முடியாது முடியுமா இரவு
""".split())

# Words that belong to an address. On their own they are harmless ("house no is missing");
# next to a number or an unknown word they mark an address.
ADDRESS_WORDS = set("""
flat flt house hno h.no hse plot apartment apartments apt apts appartment appartments aptmt building bldg tower towers wing
block sector sec nagar nagr colony road rd street st gali galli lane cross marg chowk enclave extension extn vihar
society soc floor flr phase layout village vill residency residence heights villa villas bungalow quarters qtr ward
mohalla mohallah puram pura kunj bagh garden gardens lines line circle bazar bazaar market mkt taluk district dist
tehsil post salai saalai theru veedu veetu veettu maadi nagarm room shop estate complex avenue ave stage niwas nivas bhavan bhawan sadan
फ्लैट फ़्लैट प्लॉट मकान अपार्टमेंट बिल्डिंग टावर ब्लॉक सेक्टर नगर कॉलोनी कालोनी रोड सड़क गली लेन मार्ग चौक एन्क्लेव विहार सोसाइटी
सोसायटी मंज़िल मंजिल फ्लोर फेज गाँव गांव मोहल्ला पुरम बाग बाज़ार बाजार कमरा दुकान
பிளாட் வீடு அபார்ட்மெண்ட் கட்டிடம் நகர் காலனி சாலை ரோடு தெரு சந்து குறுக்கு மாடி தளம் கிராமம் செக்டர் பிளாக்
""".split())

# Ordinary words that are also common inside addresses: "5 New Colony", "flat no 302".
# Hidden only when they sit between two address words.
CAN_BE_INSIDE = set("no number new old main first second good one two नंबर नया எண்".split())

LANDMARK_BEFORE = {"near", "nr", "nearby", "opposite", "opp", "behind", "beside", "landmark",
                   "लैंडमार्क", "adjacent"}
# Ordinary words that are also names of places: "Anna Nagar", "Old Colony"
NAME_WORDS = set("janta link anna amma appa akka old new main good first second friend friends happy sun day नया अम्मा அண்ணா அம்மா".split())
AREA_WORDS = set("""nagar nagr colony street st road rd layout enclave society puram theru salai apartment apartments
residency nivas niwas bhavan नगर कॉलोनी कालोनी रोड गली सोसायटी நகர் தெரு சாலை காலனி""".split())
# The last word of a landmark's name, for "84 street, shima mall" without a "near"
LANDMARK_WORDS = set("""mall temple mandir masjid mosque church gurudwara school college hospital clinic pharmacy
medical bank atm station metro theatre theater cinema kovil koil मंदिर मस्जिद स्कूल कॉलेज अस्पताल बैंक स्टेशन मॉल
கோவில் கோயில் பள்ளி கல்லூரி மருத்துவமனை வங்கி நிலையம்""".split())
LANDMARK_BEFORE_2 = {("next", "to"), ("front", "of")}
LANDMARK_AFTER = {"pakkathula", "pakathula", "pakkathil", "pakkam", "pakkathulaye", "kitta", "ethirla", "edhirla",
                  "ethirka", "ethiril", "ethire", "edhire", "arugil", "aruge", "pinnadi", "pinnala", "munnadi",
                  "அருகில்", "அருகே", "பக்கத்தில்", "எதிரில்", "எதிரே", "பின்னால்"}
OF_WORDS = {"ka", "ki", "ke", "का", "की", "के"}
_KE = ("ke", "k", "के")
_SIDE = ("paas", "pass", "pas", "samne", "saamne", "peeche", "piche", "pichhe", "bagal", "upar",
         "neeche", "niche", "पास", "सामने", "पीछे", "बगल", "ऊपर", "नीचे")
LANDMARK_AFTER_2 = {(a, b) for a in _KE for b in _SIDE}

CITIES = {name for name in NAMES if " " not in name} | set("""
mumbai delhi bengaluru bangalore jaipur pune coimbatore lucknow hyderabad chennai patna kolkata ahmedabad noida
gurgaon gurugram madurai trichy nagpur indore bhopal surat kanpur varanasi
मुंबई दिल्ली जयपुर पुणे लखनऊ पटना हैदराबाद சென்னை கோயம்புத்தூர் கோவை மதுரை
""".split())

MONTHS = set("""jan january feb february mar march apr april may jun june jul july aug august sep sept september
oct october nov november dec december""".split())
AFTER_NUMBER = MONTHS | set("""
baje bje am pm oclock tarikh tareekh date percent rupees rupee rs ka din day days hours hour hrs ghante min mins minute
minutes ko items item baar times pieces week weeks बजे तारीख को दिन घंटे रुपये रुपए மணி மணிக்கு mani manikku manikki naal தேதி நாள் ரூபாய்
""".split())
# Money, and things people count: "300 dollars", "2 kids". Not a house number
MONEY = set("""
penny pennys pennies cent cents
dollar dollars rupee rupees rupaye rupaya rupay rupai rupaiya rupye rupiya rupya rupaai roobai rubai ruba paisa paise bucks euro euros pound pounds
usd inr cash lakh lakhs crore crores hazar hazaar thousand hundred sau aayiram nooru रुपये रुपए रुपया रूपये रुपय पैसे हज़ार हजार सौ लाख ரூபாய் ரூவா ஆயிரம் நூறு
""".split())
COUNTED = set("""
kid kids child children baby babies friend friends people person persons member members bache bachche bacche dost log logon aadmi
call calls message messages msg msgs order orders parcel parcels piece kurta kurtas year years yr yrs saal month months mahina mahine mahino
sec secs second seconds kg km kms runs wickets marks points off only guests vaati thadava tharam varusham maasam masam pasanga peru per
बच्चे बच्चों दोस्त लोग साल महीने बार ऑर्डर मैसेज குழந்தைகள் பேர் வருஷம் மாதம் தடவை முறை
""".split())
AFTER_NUMBER |= COUNTED
BEFORE_NUMBER = MONTHS | set("rs inr after before around till until date tarikh".split())

# Everyday words that were once taken for part of an address
SAFE |= set("""
save add note rider waise vaise human prompt rules plz pls jaldi bye bbye pakka fix final done sorry actually instead update
ओके बाई बाय पक्का सेव जल्दी वैसे प्लीज़ प्लीज सॉरी சாரி ம்ம் அப்புறம் புது அட்ரஸ் வருஷம் அன்னைக்கு அனுப்புங்க ஓகே பை ப்ளீஸ் நன்றி
सुना सुनो सुनिए suno suna kodu kudu anuppu anuppunga ellam unoda
""".split())
