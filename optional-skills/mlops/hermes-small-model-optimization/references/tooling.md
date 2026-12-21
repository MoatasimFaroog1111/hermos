# مرجع أدوات Hermes

## التقطير

- PyTorch: تنفيذ KD مخصص باستخدام KL divergence وCross-Entropy.
- Transformers: Trainer أو حلقة تدريب مخصصة لنماذج Hugging Face.
- Distilabel: توليد بيانات أو مخرجات Teacher، وليس نقل الأوزان مباشرة.
- PEFT/LoRA/QLoRA: تقليل كلفة الضبط، وليست بديلًا عن KD.

## التكميم

- torchao: المسار الافتراضي داخل PyTorch؛ PTQ وQAT حسب الإصدار والعتاد.
- bitsandbytes: تحميل وتشغيل 4/8-bit وQLoRA، خصوصًا أثناء التطوير.
- ONNX Runtime: INT8 لـ CPU ومسار ONNX.
- OpenVINO/NNCF: أجهزة Intel.
- TensorRT-LLM: NVIDIA عند الحاجة لأعلى أداء.
- TFLite: Android وEdge في مسار TensorFlow.
- ExecuTorch: نشر PyTorch على الأجهزة الطرفية.
- llama.cpp/GGUF: تشغيل LLM محليًا.

## قاعدة الاختيار

1. حدّد الجهاز أولًا.
2. اختر صيغة يدعمها محرك التشغيل الفعلي.
3. ابدأ INT8 عند حساسية الدقة.
4. استخدم INT4 عند أولوية الذاكرة.
5. استخدم QAT إذا فشل PTQ في معيار القبول.
6. قِس على الجهاز الفعلي؛ عدد البتات وحده لا يحدد السرعة.

## مراجع رسمية

- PyTorch KD: https://docs.pytorch.org/tutorials/beginner/knowledge_distillation_tutorial.html
- torchao: https://pytorch.org/ao/stable/
- torchao QAT: https://docs.pytorch.org/ao/stable/workflows/qat.html
- Hugging Face Quantization: https://huggingface.co/docs/transformers/en/main_classes/quantization
- ONNX Runtime: https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html
