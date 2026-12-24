# كيف يعمل الوكيل — من الداخل

## الحلقة (the loop)

```
            ┌─────────────────────────────────────────────┐
            │                agent.run(msg)               │
            └─────────────────────────────────────────────┘
                              │
                    guardrails.check_input
                              │
              messages = [system] + memory.history + [user]
                              │
        ┌─────────────────────▼──────────────────────┐
        │  client.chat.completions.create(           │
        │      model, messages, tools=registry.schemas) │
        └─────────────────────┬──────────────────────┘
                              │
                 هل فيه tool_calls في الرد؟
                    │                     │
                   أيوه                  لأ
                    │                     │
   لكل نداء:                             └── guardrails.check_output
     guardrails.check_tool_call              │
     result = tools.run(name, args)     memory.add(assistant)
     messages.append(tool message)      return AgentResult(text, steps, …)
                    │
                    └──► ارجع للـ model مرة تانية (لحد max_steps)
```

كل خطوة بتتسجّل في الذاكرة، فلو حبيت تعيد تشغيل نفس الجلسة بتلاقي السياق موجود.

## ليه عميل واحد لكل المزوّدين

Groq و Gemini و OpenRouter و Ollama كلهم بيتكلموا نفس بروتوكول OpenAI (`/chat/completions` مع `tools`). الفرق بس في `base_url` واسم الموديل والمفتاح. علشان كده:

```python
client = OpenAI(api_key=..., base_url=...)   # نفس السطر للكل
```

الفايدة: مفيش SDK مختلف لكل مزوّد، ولو مزوّد وقع أو خلصت حدوده، التبديل سطر في `.env`.

## مسؤوليات الملفات

| ملف | مسؤوليته | ما يعرفه |
| --- | --- | --- |
| `config.py` | قراءة `.env` والتحقق منه | أسماء المزوّدين، روابط المفاتيح |
| `providers.py` | بناء العميل / العميل الوهمي | لا شيء عن الأدوات أو الذاكرة |
| `tools.py` | تنفيذ الأدوات | لا يعرف الموديل ولا الذاكرة |
| `memory.py` | تخزين الرسائل | لا يعرف من كتبها |
| `guardrails.py` | القيود والفحوصات | لا يعرف أي مزوّد |
| `agent.py` | التنسيق بين كل ما سبق | كل شيء، لكن بأقل قدر ممكن |

القاعدة: `agent.py` هو المكان الوحيد اللي يعرف عن الكل. أي ملف تاني يقدر يتغيّر لوحده.

## نقاط التوسّع

- **أداة جديدة**: `@registry.tool(...)` — لا تلمس `agent.py`.
- **مزوّد جديد**: أضف `Provider` في `config.py`. لو بيتكلم OpenAI-compatible، خلصت.
- **ذاكرة تانية**: أي class فيه `add/history/clear` يشتغل مكان `SQLiteMemory`.
- **حماية أقوى**: وسّع `Guardrails.check_tool_call` بقواعد على مستوى الأداة (مثلاً: لا كتابة ملفات إلا في مجلد معيّن).
- **تقييم**: اكتب سيناريوهات في `MockLLM` زي الاختبارات، وشغّلها كـ regression suite.

## ما لا يفعله هذا الريبو

- مفيش تنفيذ كود من الموديل (code execution) — وده مقصود.
- مفيش وصول للشبكة غير أداتين محددتين (ويكيبيديا + وقت)، وكل واحدة مسؤوليتك توسّعها.
- مفيش مصادقة ولا rate limiting — لو حوّلته لخدمة، ضيفهم في الطبقة الخارجية (FastAPI middleware).
