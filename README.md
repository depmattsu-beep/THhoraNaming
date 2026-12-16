# ตั้งชื่อตามโหราศาสตร์ไทย (Thai Hora Naming)

เว็บไซต์แนะนำชื่อจริงและชื่อเล่นไทยตามความหมาย ราศี วันเกิด และเพศ พร้อมเครื่องมือตรวจอักษรกาลกิณี เลขศาสตร์ และรายการชื่อโปรด

## โครงสร้างโฟลเดอร์

```text
ThaiHoraNaming_Website/
├─ app/
│  ├─ main.py              # FastAPI app (เสิร์ฟหน้าเว็บ + API)
│  ├─ config.py            # การตั้งค่า / อ่านไฟล์ .env
│  ├─ data_loader.py       # โหลดข้อมูล JSON
│  ├─ schemas.py           # Pydantic models
│  ├─ routers/             # home, zodiac, names, compound, numerology, favorites, ai
│  ├─ services/            # ค้นหา, แนะนำชื่อ, compound engine, เลขศาสตร์, embeddings, LLM advisor
│  ├─ data/                # ข้อมูลชื่อ ราศี วันเกิด ความหมายเลขศาสตร์ compound_words.json และ app.db
│  └─ static/              # index.html, assets (CSS/JS/รูป/วิดีโอ), ภาพราศี
├─ requirements.txt
├─ .env.example            # ตัวอย่างค่าตั้งค่าที่ไม่บังคับ
├─ .gitignore              # ซ่อน .env, app.db และไฟล์รันไทม์
├─ render.yaml             # Render Blueprint สำหรับ deploy
├─ start.bat               # เปิดเซิร์ฟเวอร์ที่ http://127.0.0.1:8000
└─ README.md
```

## วิธีรัน

ต้องมี Python 3.11 ขึ้นไป

```powershell
# ติดตั้งแพ็กเกจ (ครั้งแรกครั้งเดียว)
python -m pip install -r requirements.txt

# เปิดเซิร์ฟเวอร์
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

หรือดับเบิลคลิก `start.bat` แล้วเปิดเบราว์เซอร์ที่ <http://127.0.0.1:8000>

## Deploy บน Render

1. push โฟลเดอร์นี้ขึ้น Git repository
2. ใน Render เลือก **New → Blueprint** แล้วเชื่อม repository ที่มี `render.yaml`
3. Render จะสร้าง web service ชื่อ `thai-hora-naming` และรันคำสั่ง:
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. ใส่ค่า `GEMINI_API_KEY` ในหน้า Environment ของ service (ค่าเริ่มต้นเป็น `sync: false` จึงต้องกรอกเองใน Dashboard)
5. ถ้าไม่ใส่ `GEMINI_API_KEY` เว็บยังทำงานได้ด้วย rule-based fallback

หมายเหตุ: `app.db` ถูกซ่อนจาก Git และ Render ใช้ไฟล์ระบบชั่วคราว ข้อมูลรายการโปรดจึงอาจรีเซ็ตเมื่อ deploy ใหม่ หากต้องการเก็บถาวรให้เพิ่ม Persistent Disk และตั้ง `DATABASE_PATH` ไปยัง mount path นั้น

## ค่าตั้งค่าที่ไม่บังคับ (.env)

คัดลอก `.env.example` เป็น `.env` แล้วกรอกค่าได้ตามต้องการ:

| ตัวแปร | ค่าเริ่มต้น | คำอธิบาย |
|---|---|---|
| `GEMINI_API_KEY` | (ว่าง) | ถ้าไม่ระบุ ระบบ AI ทั้ง 4 ฟีเจอร์จะทำงานในโหมด rule-based fallback |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | โมเดลที่ใช้เมื่อมี API key |
| `CORS_ORIGINS` | `*` | รายการ origin ที่อนุญาต (คั่นด้วย comma) |
| `DATABASE_PATH` | `app/data/app.db` | ตำแหน่งไฟล์ SQLite ของรายการโปรด |
| `EMBEDDING_CACHE_DIR` | `app/data/cache` | ตำแหน่งแคช embedding |

## API หลัก

- `GET /api/health` — สถานะระบบและจำนวนข้อมูล
- `GET /api/zodiacs`, `GET /api/zodiacs/{id}/names`, `GET /api/weekdays`, `GET /api/nicknames` — ข้อมูลราศี วันเกิด ชื่อจริง/ชื่อเล่น
- `POST /api/names/search` — ค้นชื่อตามความหมาย/วันเกิด/เพศ
- `GET /api/compound/words` — คลังคำหน้าคำหลังบาลี–สันสกฤตสำหรับหน้า “สร้างชื่อมงคล” (คำหน้า 41 คำ / คำหลัง 40 คำ)
- `POST /api/compound/create` — ประกอบชื่อจากคำในคลังตามกฎ M/V/P/N/E พร้อมตรวจกาลกิณีและเลขศาสตร์ และรับ `exclude_names`/`exclude_fronts` ได้
- `POST /api/compound/ai-create` — รับประโยคความต้องการอิสระ ให้ Gemini (`gemini-3.1-flash-lite`, temperature 0.65) ทำหน้าที่เป็นคลังรากศัพท์บาลี–สันสกฤตขนาดใหญ่ สร้างคู่รากศัพท์ 20–25 คู่พร้อมโครงสร้างสนธิ แล้วให้ engine ตรวจและประสมคำแบบ deterministic (fallback อัตโนมัติเมื่อไม่มี API key); รับ `exclude_names`/`exclude_fronts` เพื่อกันชื่อซ้ำข้ามคำสั่งในเซสชัน
- `POST /api/numerology` — คำนวณเลขศาสตร์ชื่อ (รองรับชื่อ + นามสกุล), `GET /api/numerology/numbers` — ความหมายเลข 1–100
- `GET/POST/DELETE /api/favorites` — รายการชื่อโปรด (ระบุ `X-Client-Id`)
- `POST /api/ai/smart-search` — ค้นหาด้วย AI (fallback อัตโนมัติเมื่อไม่มี API key)
- `POST /api/ai/analyze-name` — วิเคราะห์ชื่อด้วย AI
- `POST /api/ai/compare-favorites` — เปรียบเทียบรายการโปรดด้วย AI
- หน้าเอกสาร API: <http://127.0.0.1:8000/docs>

## หมายเหตุ

- ข้อมูลชื่อจริง 2,836 ชื่อ (คลังเดิม 886 ชื่อ ผสานกับไฟล์ `ThaiPersonName.xlsx` โดยให้ข้อมูลจากไฟล์ใหม่มาก่อนเมื่อชื่อซ้ำกัน 211 ชื่อ) และชื่อเล่น 467 ชื่อ (คลังเดิม 153 ชื่อ + ไฟล์ `nicknames_cleaned_filled.xlsx` 314 ชื่อ) อยู่ใน `app/data/` (มีไฟล์สำรอง `*.bak`)
- คลังชื่อจริงจาก `ThaiPersonName.xlsx` ประกอบด้วย Sheet1 (300 ชื่อ พร้อมเพศ คำอ่าน และคำทับศัพท์), Sheet2 (1,150 ชื่อ พร้อมลิงก์ S-Mom Club), Sheet3 (789 ชื่อผู้หญิงตามวันเกิด) และ Sheet4 (38 ชื่อ) โดยชื่อที่ไฟล์ใหม่ไม่ได้ระบุความหมายหรือเพศจะใช้ข้อมูลเดิมจากคลังแรกเติมให้
- รายการที่ยังไม่ระบุเพศถูกจำแนกตามเกณฑ์ 5 ขั้น (คลังยืนยันเพศ → หน่วยคำ/คำลงท้าย → รูปสระบาลี–สันสกฤต → หมวดความหมาย → คำที่ใช้ร่วมกันจริง) และค่าเริ่มต้นของกรณีกำกวมคือ `unisex`; รายการที่จำแนกในรอบนี้มี `gender_source: "thai_societal_rule"` และ traits ถูกจำกัดไม่เกิน 2 ค่า
- หน้า “สร้างชื่อมงคล” (`#compound`) รับประโยคความต้องการแบบอิสระ ให้ Gemini (`gemini-3.1-flash-lite`) ทำหน้าที่เป็นคลังรากศัพท์บาลี–สันสกฤตขนาดใหญ่และสร้างคู่รากศัพท์ 20–25 คู่พร้อมฟิลด์โครงสร้าง (stem, onset, pre_syllable, samasa_form, final_vowel, alt_stem, sandhi_type, p_form และฟิลด์คำหลัง) จากนั้น engine จะแทนที่คำที่อยู่ใน `app/data/compound_words.json` ด้วยรูปที่ตรวจแล้ว และนำทุกคู่เข้าฟังก์ชัน deterministic ตามลำดับ E → N → P → V → M เพื่อตรวจรูปสะกด อักขรวิธีไทย คำต้องห้าม มาตรา 8 กาลกิณี และแนบเลขศาสตร์
- ระบบกันชื่อซ้ำหลายชั้น: ภายในชุดเดียวชื่อ/คำหน้า/คำหลังต้องไม่ซ้ำกัน, ถ้าชื่อยังไม่ครบจะเรียก Gemini รอบเสริมพร้อมแนบรายการที่ได้แล้ว, และหน้าเว็บเก็บประวัติชื่อ (สูงสุด 60) กับคำหน้า (สูงสุด 25) ส่งเป็น `exclude_names`/`exclude_fronts` ทุกครั้งที่กดสร้างชุดใหม่
- โหมด AI ของหน้า `#compound` ใช้ `POST /api/compound/ai-create`; หากไม่มี `GEMINI_API_KEY` หรือเรียก Gemini ไม่สำเร็จ ระบบจะสลับเป็น rule-based fallback ที่จับคู่ความหมายจากคลังสำรอง 41 คำหน้า/40 คำหลัง และสกัดวันเกิด/เงื่อนไขสระด้วย Regex แล้วยังสร้างชื่อได้ต่อเนื่อง
- ตัวอย่างกรณีทดสอบ 12 กรณี (ธนภัทร M1, แพทยศาสตร์ M3, วราภรณ์ V1, รัตนาภรณ์ V1, สุริโยทัย V1, สามัคคยาจารย์ V3, ราชินูปถัมภ์ V3, สมุทัย N1, มโนภาพ P2, และกรณีปฏิเสธ G1/G4/P) ผ่านทั้งหมด
- หน้าเว็บทั้งหมดอยู่ใน `app/static/` และใช้ API แบบ same-origin (ไม่ต้องแก้ URL เมื่อย้ายเครื่อง)
- ไม่ควรเก็บข้อมูลส่วนบุคคลจริงบนเซิร์ฟเวอร์สาธารณะ เนื่องจากระบบยังไม่มีบัญชีผู้ใช้/ระบบยืนยันตัวตน
