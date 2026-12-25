# AI Agent Starter

ريبو بداية كامل علشان تبني وكيل ذكاء اصطناعي (AI Agent) بنفسك: أدوات، ذاكرة، حماية، مخرجات منظّمة، و multi-agent — كل ده في كود قصير تقدر تقراه في نص ساعة.

شغّال على أربع مزوّدين مجانيين، وتقدر تبدّل بينهم بسطر واحد في `.env`:

| المزوّد | مفتاح مجاني؟ | الموديل الافتراضي | بتجيب المفتاح منين |
| --- | --- | --- | --- |
| Groq | أيوه — خطة Free من غير كارت | `openai/gpt-oss-120b` | https://console.groq.com/keys |
| Google Gemini | أيوه — Free tier لموديلات Flash / Flash-Lite / Helium | `gemini-3.8-flash` | https://aistudio.google.com/apikey |
| OpenRouter | أيوه — أي موديل آخره `:free` | `z-ai/glm-5.3:free` | https://openrouter.ai/keys |
| Ollama | أيوه — بيشتغل على اللابتوب، من غير نت ولا مفتاح | `gpt-oss:20b` | https://ollama.com/download |

> **حاجة عن المفاتيح، بصراحة:** مفيش مفاتيح جوه الريبو، وده مقصود. المفتاح بيتولد من حسابك إنت، وأي مفتاح يتحط في ريبو (حتى خاص) بيتسجّل في الـ git history وبيبقى مكشوف لأي حد عنده وصول للريبو. الطريقة الصح — واللي معمولة هنا — إن الريبو يبقى جاهز للمزوّدين، والمفتاح يعيش في `.env`، و`.env` مش بيتعملّه commit. الخطوات تحت بتاخد دقيقتين.

---

## التشغيل في ٥ دقايق

### ١) نزّل الريبو

```bash
git clone https://github.com/sara-assistant-eg/ai-agent-starter.git
cd ai-agent-starter
```

### ٢) بيئة بايثون (3.10 أو أحدث)

```bash
python -m venv .venv
```

فعّل البيئة حسب نظامك:

**Windows PowerShell:**
```powershell
.\.venv\Scripts\Activate.ps1
```
لو سياسة التنفيذ منعت التفعيل، شغّل الأمر ده مرة واحدة في نفس النافذة:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```
الأمر ده بيأثر على الجلسة الحالية بس، ومش بيغيّر إعدادات الجهاز.

**Windows CMD:**
```bat
.venv\Scripts\activate.bat
```

على Windows، الـ CLI بيفرض UTF-8؛ لو العربي لسه ظاهر معكوس بصريًا فده قيد bidi في الـ console، استخدم Windows Terminal أو وجّه الإخراج لملف وافتحه في VS Code.

لو أداة الوقت قالت إن قاعدة بيانات المناطق الزمنية ناقصة على Windows، شغّل `pip install tzdata`.

**macOS/Linux:**
```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

### ٣) مفتاح مجاني — اختار مزوّد واحد بس

**Groq (الأسرع، وده الافتراضي):**
1. افتح https://console.groq.com/keys واعمل حساب (بإيميل أو جوجل).
2. اضغط **Create API Key**، سمّيه `agent-starter`.
3. انسخ المفتاح فورًا — بيظهر مرة واحدة. لو ضاع، اعمله واحد جديد.
4. مفيش كارت، خطة Free. حدود الاستخدام بتظهر على https://console.groq.com/settings/limits

**Google Gemini (أكبر سياق، 1M توكن):**
1. افتح https://aistudio.google.com/apikey
2. **Create API key** → اختار مشروع أو خلّيه يعمل واحد.
3. انسخ المفتاح.

**OpenRouter (أكبر اختيار موديلات):**
1. افتح https://openrouter.ai/keys
2. **Create key**، وحدّد له سقف استخدام لو حبيت.
3. الموديلات المجانية هي اللي آخِرها `:free`. لو عايز واحد قوي وسريع: `z-ai/glm-5.3:free`، ولو مش عارف تختار: `openrouter/free`.

**Ollama (من غير نت خالص):**
1. نزّل من https://ollama.com/download وثبّته.
2. `ollama pull gpt-oss:20b` مرة واحدة.
3. مش محتاج مفتاح، بس خلّي `LLM_PROVIDER=ollama`.

### ٤) حط المفتاح وشغّل

```bash
# Windows (PowerShell or CMD)
copy .env.example .env
# macOS/Linux
cp .env.example .env
# افتح .env وحط المفتاح جنب الاسم الصح، مثلاً:
#   LLM_PROVIDER=groq
#   GROQ_API_KEY=gsk_...

python -m agent_starter --check          # يتأكد إن المفتاح شغال
python -m agent_starter "الساعة كام في القاهرة، و٨٥٠ * ٠.١٤ كام؟"
```

المفروض تشوف الوكيل بينده على أداتين (`get_current_time` و `calculate`) ويرجعلك الإجابة.

---

## الأوامر

```bash
python -m agent_starter "سؤالك"                 # اسأل الوكيل
python -m agent_starter --provider gemini "..."  # بدّل المزوّد من غير ما تلمس .env
python -m agent_starter --model openai/gpt-oss-20b "..."
python -m agent_starter --session mostafa "..."  # ذاكرة منفصلة لكل موضوع
python -m agent_starter --sessions               # اعرض الذاكرات المحفوظة
python -m agent_starter --clear-session          # امسح ذاكرة الجلسة
python -m agent_starter --tools                  # الأدوات المتاحة
python -m agent_starter --list-providers         # المزوّدين ولينكات المفاتيح
python -m agent_starter --check                  # اختبار سريع للمفتاح
python -m agent_starter --verbose "..."          # يشوف كل خطوة وكل أداة
```

---

## السبعة مكونات — وكل واحد فين في الكود

الفيديو رقم ٢ في البلاي ليست بيشرح السبعة؛ ده نفس الترتيب مطبَّق هنا:

| المكوّن | الملف | بيعمل إيه |
| --- | --- | --- |
| 1. اختيار الموديل والمزوّد | `agent_starter/config.py` + `providers.py` | مزوّد واحد بواجهة OpenAI-compatible، والتبديل من `.env` |
| 2. الذاكرة | `agent_starter/memory.py` | SQLite، رسالة في كل صف، جلسات منفصلة |
| 3. الأدوات | `agent_starter/tools.py` | سجل أدوات + JSON Schema لكل أداة، والوكيل هو اللي يختار |
| 4. المخرجات المنظّمة | `agent_starter/schemas.py` + `agent.run_structured` | JSON + تحقق Pydantic + محاولة تانية لو فشل |
| 5. التحكم والتوجيه | `agent_starter/agent.py` | الـ loop نفسه: موديل → أداة → موديل → إجابة |
| 6. الاسترجاع من الأخطاء | `agent.py` + `tools.py` | أداة بترجع `ERROR: ...` بدل ما ترمي exception، والموديل بيصلّح مساره |
| 7. الحماية والتقييم | `agent_starter/guardrails.py` | حدود، allowlist للأدوات، tripwire على الأسرار، مراجعة المخرجات |

---

## هيكل المشروع

```
agent_starter/
  config.py       المزوّدين والإعدادات
  providers.py    عميل OpenAI-compatible + MockLLM للاختبارات
  tools.py        الأدوات (وقت، حساب، ويكيبيديا، قراءة ملف)
  memory.py       ذاكرة الجلسات على SQLite
  guardrails.py   الحدود والفحوصات
  schemas.py      مخرجات منظّمة بـ Pydantic
  agent.py        الـ loop
  cli.py          الأوامر
examples/
  01_basic.py       أبسط وكيل: موديل + أداتين
  02_custom_tool.py إزاي تضيف أداة بتقرا CSV
  03_multi_agent.py خبير جوه أداة (agents-as-tools)
  04_structured.py  مخرجات منظّمة جاهزة للاستخدام
tests/            ٣١ اختبار بيشتغلوا من غير أي مفتاح
docs/ARCHITECTURE.md
data/expenses.csv   بيانات تجريبية
```

---

## إزاي تضيف أداة جديدة

الأداة = اسم + وصف + schema + دالة بايثون. الوصف هو اللي الموديل بيقراه علشان يقرر يستخدمها ولا لأ، فاكتبه كويس.

```python
from agent_starter.tools import default_registry

registry = default_registry()

@registry.tool(
    "convert_currency",
    "Convert an amount from one currency to another using today's rate.",
    {
        "type": "object",
        "properties": {
            "amount": {"type": "number"},
            "from_currency": {"type": "string", "description": "e.g. USD"},
            "to_currency": {"type": "string", "description": "e.g. EGP"},
        },
        "required": ["amount", "from_currency", "to_currency"],
    },
)
def convert_currency(amount: float, from_currency: str, to_currency: str) -> str:
    rate = ...  # نادِ API أو اقرا من ملف
    return f"{amount * rate:.2f} {to_currency}"
```

قاعدتين بس: خليها ترجع string قصير (الموديل بيقراه)، ولو حصل خطأ ارمي exception عادي — الـ registry هيحوّله لـ `ERROR: ...` والموديل هيتعامل.

---

## الذاكرة

كل رسالة (المستخدم، قرار الأداة، نتيجة الأداة، الإجابة) بتتخزن في `agent_memory.sqlite3` تحت اسم جلسة. لما تشغّل تاني بنفس `--session`، الوكيل بيقرا آخر ٢٠ رسالة ويفضل فاكر السياق. الملف ده مش بيتعملّه commit (في `.gitignore`).

لو عايز ذاكرة أطول: زوّد `history_limit`، أو خزّن ملخص (summary) بدل الرسائل القديمة، أو استبدل `SQLiteMemory` بأي حاجة تانية — الوكيل بينده `add()` و `history()` و `clear()` بس.

---

## الذاكرة في نسخة الويب (api/chat.py) — بالتفصيل

نسخة الويب بتشتغل كـ serverless function على Vercel، والفرق بينها وبين الـ CLI مهم:

**اللي بيتخزن على السيرفر:** ملف SQLite واحد على المسار اللي في `MEMORY_PATH` (على Vercel: `/tmp/agent_memory.sqlite3`). الوكيل بيكتب فيه صف لكل رسالة: نص المستخدم، رسائل الموديل (بما فيها نداءات الأدوات)، نتيجة كل أداة، والإجابة النهائية. الجدول `messages(session_id, created_at, payload)`، والجلسة هي الـ id العشوائي اللي المتصفح بيبعته (`agent_session`).

**طول عمره:** الملف ده جوه `/tmp` لنسخة واحدة من الـ function. بيعيش طول ما النسخة "سخنة" (warm)، وبيمسح نفسه لما Vercel يعيد تدوير النسخة أو مع كل deploy. مفيش قاعدة بيانات خارجية، ولا KV، ولا تخزين دائم، ومفيش كود بيمسح الملف — الاختفاء بيحصل مع دورة حياة النسخة بس.

**اللي مش بيتخزن:** مفيش حساب للمستخدمين، ولا cookies، ولا ملفات على قرص دائم. عدّاد الـ rate limit (`_HITS`) في ذاكرة العملية بس. الصور اللي أداة `page_image` بتجيبها بتعدّي من `/api/img` من غير أي تخزين.

**سياق المحادثة:** لأن كل طلب ممكن يروح لنسخة تانية، المتصفح بيحتفظ بالمحادثة في الصفحة وبيبعتها مع كل طلب (`history`، آخر ١٢ دور)، والـ API بينضّفها (`user`/`assistant` نص بس، كل رسالة ١٢٠٠ حرف كحد أقصى) وبيبعتها للموديل قبل الرسالة الجديدة. لو الـ history موجود، الوكيل بيستخدمه بدل ذاكرة SQLite. المحادثة نفسها مش متخزنة في المتصفح — إعادة تحميل الصفحة بتمسح الخيط الظاهر.

**اللوجز:** الـ handler بيلغي access log (`log_message` بترجع فورًا). اللي بيتكتب في لوج Vercel هو سطور الأخطاء بس: `[chat] <where>: <ExceptionType>: <message>`، وتحذير الـ guardrails لما يلاقي عبارة حقن. محتوى الرسائل وبروفايل المالك مش بيتكتبوا في اللوج.

**المفتاح:** `GROQ_API_KEY` في environment variables على Vercel، بيتقرا على السيرفر بس. الصفحة ملف ثابت `public/index.html` مفيهاش أي مفتاح.

---

## الحماية (Guardrails)

الملف `guardrails.py` فيه أربع حاجات بسيطة بتوقف أغلب الأخطاء الشائعة:

1. **حدود**: طول الرسالة، عدد الخطوات، عدد نداءات الأدوات.
2. **allowlist**: تقدر تحدد الأدوات المسموحة في جلسة معيّنة.
3. **Tripwire**: لو المخرجات فيها شكل مفتاح API، أو arguments فيها `..` (محاولة قراءة ملف بره `data/`)، الوكيل بيقف.
4. **تنبيه حقن**: لو النص فيه عبارات زي "ignore previous instructions" بيطبع تحذير — من غير ما يمنع، لأن المستخدم ممكن يكون بيقتبس إيميل.

دي heuristics مش أمان حقيقي. في الإنتاج: صلاحيات على مستوى الأدوات، sandbox، تسجيل كامل، وتقييم دوري (evals) على حالات حقيقية.

---

## المخرجات المنظّمة

بدل ما تـ parse نص، عرّف شكل البيانات بـ Pydantic:

```python
from agent_starter.schemas import TravelPlan

plan = agent.run_structured("٣ أيام في الإسكندرية بـ٤٠٠ دولار", TravelPlan)
print(plan.days, plan.budget_usd)
```

لو الموديل رجّع JSON ناقص أو غلط، الوكيل بيبعتله الخطأ ويطلب منه تاني (مرة واحدة).

---

## الاختبارات و CI

```bash
pip install -r requirements-dev.txt
python -m pytest      # ٣١ اختبار، من غير مفتاح ومن غير نت
ruff check .
```

الاختبارات بتستخدم `MockLLM` اللي بيرد بسيناريو جاهز، فبتقدر تختبر الـ loop كله (نداء أداة → نتيجة → إجابة، حدود الخطوات، الذاكرة، الـ tripwire) من غير ما تصرف توكن واحد. نفس الحاجات شغالة في GitHub Actions على بايثون 3.10 و 3.12.

---

## حل المشاكل

| المشكلة | السبب والحل |
| --- | --- |
| `Missing GROQ_API_KEY` | المفتاح مش في `.env` أو الاسم غلط. جرّب `python -m agent_starter --check`. |
| `429 Too Many Requests` | خلصت حدود الخطة المجانية للموديل ده. استنى دقيقة، أو بدّل موديل، أو بدّل مزوّد. |
| `model not found` / `does not exist` | اسم الموديل اتغير. `--list-providers` بيوريك الافتراضي، واللينكات بتاعة كل مزوّد فيها القائمة الحالية. |
| الموديل بيرد من غير ما يستخدم الأدوات | مش كل الموديلات المجانية بتدعم tool calling كويس. جرّب `openai/gpt-oss-120b` على Groq أو `gemini-3.8-flash`. |
| Ollama بيرفض الاتصال | اتأكد إن Ollama شغال: `ollama list`، وإن `OLLAMA_BASE_URL=http://localhost:11434/v1`. |
| الوكيل بيلف في نفس المكان | قلّل `AGENT_MAX_STEPS`، وحسّن وصف الأداة، وزوّد في الـ system prompt إنه يقول "مش عارف" بدل ما يخمّن. |

---

## اللي لسه ناقص (خارطة الطريق)

الريبو ده بيوصلك لوكيل شغّال وفاهم. علشان تبقى production محتاج كمان:

- **Framework**: LangGraph أو OpenAI Agents SDK لما الـ loop بتاعك يبقى معقّد (حالات، فروع، retries).
- **MCP**: توصيل أدوات من سيرفرات MCP بدل ما تكتبها بإيدك.
- **RAG حقيقي**: قاعدة فيكتور (pgvector / Qdrant) + chunking، بدل قراءة ملف واحد.
- **Evals**: مجموعة حالات + قياس نجاح، مش تجربة يدوية.
- **Deploy**: FastAPI + Docker، وrate limiting، وتكلفة/توكنز في الداشبورد.
- **Observability**: tracing (زي Langfuse) علشان تشوف كل خطوة في الإنتاج.

---

## إيه اللي شغال النهارده، وإيه اللي لسه ناقص

النسخة اللي شغالة على sara-ai-agent.vercel.app هي اللي الكلام ده بيوصفها. القسم ده
مقصود إنه يكون صريح، علشان أي حد يقرا الريبو (ومدرّس تقني بالأخص) يشوف الحدود
الحقيقية بدل ما يكتشفها بنفسه.

**شغال:**
- واجهة محادثة عربية RTL، ردود streaming، سطر أدوات بيبان أثناء الشغل، قراءة صوتية،
  وكود دخول واحد بيحمي الصفحة العامة من إن أي حد يحرق المفتاح.
- حلقة agent عادية (موديل ← أداة ← موديل) بأدوات: `wikipedia_summary` (بفحص موضوع
  إن الصفحة اللي رجعت هي فعلاً اللي اتسأل عنها)، `fetch_url` (بحماية SSRF)،
  `page_image`، `calculate` (الحساب بيتعمل في السيرفر، مش تخمين من الموديل)،
  و`get_current_time`.
- سلسلة مزودين من متغيرات البيئة (Gemini / OpenRouter / Groq)، إعادة محاولة على
  429 و5xx بس مع احترام تلميح المزود، وفشل متسلسل للموديل اللي بعده.
- كاش ردود 24 ساعة بمفتاح سؤال مطبَّع: السؤال المتكرر بيتكلف صفر توكنز.
- ذاكرة محادثات وقاعدة معرفة في Postgres (schema `agent`)، ولوحة `/admin` بكود
  منفصل، بتوقيت القاهرة.
- تقييم 👍/👎 تحت كل إجابة مع تعليق سطر واحد، وملخص أسوأ الإجابات في `/admin`.
- فلاتر على الإخراج: بيانات تواصل، أشكال مفاتيح API، تسريب نص البرومبت، ومنع
  الإجابة عن شخص من غير مصدر (بترجع «مش متأكد» بدل التخمين).

**لسه ناقص أو محدود:**
- حدود المزود المجاني هي السقف الحقيقي: 100 طلب في اليوم لكل موديل على Groq،
  وسقف توكنز في الدقيقة. الموديل الأخير في السلسلة (`allam-2-7b`) ما بيدعمش
  الأدوات، فأسئلة الهوية بتتعامل معاه عن طريق بحث السيرفر مش عن طريق الأداة.
- مفيش حسابات ولا تعدد مستخدمين: كود دخول واحد مشترك، وكل الجلسات مجهولة.
- الكاش متخزن في جدول الرسائل مش في جدول مخصص، وصلاحيته 24 ساعة ثابتة.
- حد الرسائل: على D1 بقى ذرّي فعلاً (statement واحد بـRETURNING على جدول
  rate_limits). على Postgres لسه في الذاكرة ولكل instance (بيفشل مقفول).
- البحث عن الأشخاص والأعمال على ويكيبيديا بس. مفيش بحث ويب عام (Google/Bing)
  ومفيش RAG على ملفات المستخدم.
- البحث في قاعدة المعرفة keyword search على تسع مصادر (full-text في Postgres،
  مش vector search. مفيش embeddings ولا pgvector في المسار الشغال.
- الردود مقصودة تكون قصيرة (حد 420 توكن)، فالأجوبة الطويلة محتاجة طلب صريح.
- الاختبارات unit بس (81 اختبار)، مفيش اختبارات متصفح E2E.

**قاعدة البيانات:** `DB_BACKEND=postgres` (الافتراضي) أو `DB_BACKEND=d1` لـCloudflare D1.
الاتنين ورا `api/store.py`، فالنقل بينهم متغير بيئة مش إعادة كتابة. على D1 لازم
`CLOUDFLARE_ACCOUNT_ID` و`CLOUDFLARE_D1_DATABASE_ID` و`CLOUDFLARE_API_TOKEN`.

**متغيرات البيئة المطلوبة:** `GROQ_API_KEY` (أو `GEMINI_API_KEY` /
`OPENROUTER_API_KEY`)، `MODEL`، `MODEL_FALLBACK`، `ACCESS_CODE`، `ADMIN_CODE`،
و`DATABASE_URL` لو عايز الذاكرة واللوحة تشتغل.

## الترخيص

Copyright 2026 Mostafa Naeam. Licensed under the [Apache License, Version 2.0](LICENSE).

## Migration to run once (rate limiting)

The in-memory limiter is per instance and fails closed. The atomic version is one
statement per request:

```sql
create table if not exists agent.rate_limits (
  ip_hash text not null,
  day date not null,
  count int not null default 0,
  updated_at timestamptz not null default now(),
  primary key (ip_hash, day)
);

insert into agent.rate_limits (ip_hash, day, count) values ($1, current_date, 1)
on conflict (ip_hash, day) do update set count = agent.rate_limits.count + 1, updated_at = now()
returning count;
```

`ip_hash` carries the per-IP hash, or the reserved key `__global__` for the
site-wide counter. Read-then-write lets two simultaneous requests both pass.
