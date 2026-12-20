---
name: telugu-movie-recap
description: High-retention Telugu movie recap storytelling skill analyzing viral YouTube Telugu recap pacing, conversational Hyderabad/Andhra spoken Telugu & Tinglish vocabulary, curiosity hooks, and strict elimination of off-screen actor news and robotic VLM camera descriptions.
---

# Viral Telugu Movie Recap Storytelling Runbook

Use this skill whenever generating, polishing, or reviewing Telugu (`te`, `natural_mix`, or `tinglish`) movie recap narration and scripts inside CineCut Studio.

## 1. Zero Off-Screen Actor / Production News (Hard Constraint)
A movie recap tells **only the fictional story happening inside the film**. Never include:
- Real-world actor career history (*"after proving himself in Mem Famous"*, *"reappears on screen after a long gap"*, *"makes his debut"*).
- Publish timestamps, box office, OTT streaming dates, director interviews, or film review ratings (*"May 8, 2026"*, *"First half is slow"*, *"Music scored by..."*).
- Always refer to characters by their in-story names (`Raju`, `Maaya`, `Sam Babu`, `Laxman Bheri`, `Sivudu`), NOT the real actors (`Sumanth Prabhas`, `Jagapathi Babu`, `Ravi Teja`) except at most once in parentheses during character introduction.

## 2. Viral Telugu Recap Structure (Why Viewers Watch Until the End)
Top Telugu recap channels hook viewers with **tension, curiosity gaps, and causal connection** — never isolated encyclopedia summaries:
1. **Cold-Open Hook (0:00–0:08)**: State the central ironic premise or high-stakes collision in one crisp punch, ending with a natural transition: `"Idhe <Title> katha — miss avvakunda chudandi, start cheddaam!"`
2. **Setup & Stakes (First 20%)**: Clearly establish WHO the hero is, WHAT they want, and WHO stands in their way.
3. **Escalation With Causal Bridges**: Every beat must connect to the previous beat using real spoken connectors:
   - `"Kaani ikkada oka pedda twist..."` (But here's a big twist...)
   - `"Ee okka incident tho story motham turn avtundi..."` (Because of this one incident, the whole story turns...)
   - `"Intalo unexpected ga..."` (Meanwhile, unexpectedly...)
   - `"Daani valla..."` / `"So automatic ga..."` (Because of that...)
4. **Never Narrate Camera Angles**: Convert visual/VLM observations into story tension — NEVER say `"a person in this frame looks neutral"` or `"blurry background"` (`"phrem"`, `"vyakteekarana tatasthangaa"`). Always frame WHO wants WHAT or WHY tension rises.
5. **Suspense Climax / Cliffhanger CTA**: Leave viewers curious right before the final reveal with natural casual Telugu: `"Next em jaruguthundo chudaalante, Part 2 kosam ippude subscribe chesi bell icon click cheyandi!"`

## 3. Natural Modern Spoken Telugu vs Bookish 90s Telugu
Never use stiff Sanskritized / Google-Translate textbook phrasing. Always use everyday Hyderabad/Andhra conversational spoken Telugu & natural English loanwords:

| Avoid (Bookish / Robotic) | Use (Natural Spoken Telugu / Tinglish) |
|---|---|
| నిజాయితీగల ప్రభుత్వోద్యోగి | హానెస్ట్ గవర్నమెంట్ ఆఫీసర్ (`honest officer`) |
| కళాశాల విద్యార్థి | కాలేజ్ స్టూడెంట్ (`college student`) |
| సుందరమైన గ్రామాలలో | అందమైన విలేజెస్ లో (`beautiful villages lo`) |
| ప్రశాంతమైన పల్లెటూరి నేపథ్యంలో | ప్రశాంతమైన విలేజ్ లో (`peaceful village lo`) |
| అమితంగా ప్రేమిస్తాడు | చాలా ప్రేమిస్తాడు (`chaala love chestadu`) |
| తలపెడతాడు / జోక్యం చేసుకుంటాడు | వెంటనే ఎంటర్ అవుతాడు (`enter avutadu`) |
| భావరహితంగా / తటస్థంగా | ఎలాంటి ఎక్స్‌ప్రెషన్ లేకుండా (`silent gaa` / `serious gaa`) |
| వ్యక్తీకరణ / సంభాషణలో | ఎక్స్‌ప్రెషన్ / మాటల్లో (`expression` / `maatallo`) |
| అంచనాలకు సవాలుగా మారింది | పెద్ద ఛాలెంజ్ గా మారింది (`pedda challenge ga maarindi`) |
| పెద్ద ఘర్షణకు వేదిక ఏర్పాటు చేశాడు | పెద్ద ఫైట్ కి దారి తీస్తుంది (`pedda fight ki daari teestundi`) |
| కూలదోయగలడు / విచ్ఛిన్నం | కూల్చేయగలడు / బ్రేక్ అవుతుంది (`break chestadu`) |

## 4. Hima TTS & Romanized Tinglish Sync Rules
- Display `narration` in clean readable **Tinglish** (`honest`, `railway station`, `police`, `college`, `love`) OR **Natural Telugu + English Mix**, while keeping `tts_narration` 100% Telugu phonetic syllables (`హానెస్ట్`, `రైల్వే స్టేషన్`, `మాస్ జాతర`, `సబ్స్క్రైబ్` with no ASCII) so voice pronunciation stays natural and crisp.
- Maintain continuous pacing (`~40–46` tightly grounded beats for a 4-minute recap, `<= 1.25s` breathing pause between beats, zero silent captionless gaps).
