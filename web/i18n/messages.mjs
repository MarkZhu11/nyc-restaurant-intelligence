// Translations keyed by the source text exactly as it appears on the page (whitespace collapsed).
// Source language is whatever the page was written in; that language's column is omitted.
// Machine-assisted first draft: every language except English and Chinese needs native review.
// Coverage check: node web/tools/i18n-coverage.mjs

export const MESSAGES = {
  // ── Shared chrome: navigation, app bar, footer ─────────────────────────
  "Restaurant comparison": {
    zh: "餐厅比较", es: "Comparar restaurantes", ja: "レストラン比較", ko: "레스토랑 비교",
    it: "Confronto ristoranti", bn: "রেস্তোরাঁ তুলনা",
  },
  "Inspection risk analyzer": {
    zh: "检查风险分析", es: "Análisis de riesgo de inspección", ja: "検査リスク分析",
    ko: "위생 점검 위험 분석", it: "Analisi del rischio ispezioni", bn: "পরিদর্শন ঝুঁকি বিশ্লেষণ",
  },
  "Customer report generator": {
    zh: "客户报告生成", es: "Generador de informes", ja: "顧客レポート作成", ko: "고객 보고서 생성",
    it: "Generatore di report", bn: "গ্রাহক রিপোর্ট তৈরি",
  },
  "Market trends": {
    zh: "市场趋势", es: "Tendencias del mercado", ja: "市場トレンド", ko: "시장 동향",
    it: "Tendenze di mercato", bn: "বাজারের প্রবণতা",
  },
  "Outdoor dining": {
    zh: "户外餐饮", es: "Comedor al aire libre", ja: "屋外飲食", ko: "야외 식사",
    it: "Dehors", bn: "বাইরে বসে খাওয়া",
  },
  "Neighborhood opportunity": {
    zh: "社区机会", es: "Oportunidad por barrio", ja: "地域の出店機会", ko: "동네별 기회",
    it: "Opportunità di quartiere", bn: "পাড়ার সুযোগ",
  },
  "What changed": {
    zh: "最近变化", es: "Qué cambió", ja: "最近の変化", ko: "최근 변화",
    it: "Cosa è cambiato", bn: "কী বদলেছে",
  },
  "Data lineage": {
    zh: "数据来源", es: "Origen de los datos", ja: "データの出典", ko: "데이터 출처",
    it: "Origine dei dati", bn: "ডেটার উৎস",
  },
  "All tools": {
    zh: "全部工具", es: "Todas las herramientas", ja: "すべてのツール", ko: "전체 도구",
    it: "Tutti gli strumenti", bn: "সব টুল",
  },
  "Restaurant Intelligence home": {
    zh: "Restaurant Intelligence 首页", es: "Inicio de Restaurant Intelligence",
    ja: "Restaurant Intelligence ホーム", ko: "Restaurant Intelligence 홈",
    it: "Home di Restaurant Intelligence", bn: "Restaurant Intelligence হোম",
  },
  "Platform navigation": {
    zh: "平台导航", es: "Navegación", ja: "サイト内ナビゲーション", ko: "사이트 탐색",
    it: "Navigazione", bn: "নেভিগেশন",
  },
  "Validated snapshot": {
    zh: "已验证快照", es: "Copia validada", ja: "検証済みスナップショット", ko: "검증된 스냅샷",
    it: "Copia convalidata", bn: "যাচাই করা স্ন্যাপশট",
  },
  "Live API": {
    zh: "实时 API", es: "API en vivo", ja: "ライブ API", ko: "실시간 API", it: "API in tempo reale",
    bn: "লাইভ API",
  },
  "Evidence before assumptions.": {
    zh: "先有证据，再下判断。", es: "Primero la evidencia, después las conclusiones.",
    ja: "推測より先に証拠を。", ko: "가정보다 증거가 먼저입니다.",
    it: "Prima le prove, poi le ipotesi.", bn: "অনুমানের আগে প্রমাণ।",
  },

  // ── Portal home (authored in Chinese and English) ──────────────────────
  "跳转到工具": {
    en: "Skip to the tools", es: "Ir a las herramientas", ja: "ツールへ移動", ko: "도구로 건너뛰기",
    it: "Vai agli strumenti", bn: "টুলে যান",
  },
  "Restaurant Intelligence 首页": {
    en: "Restaurant Intelligence home", es: "Inicio de Restaurant Intelligence",
    ja: "Restaurant Intelligence ホーム", ko: "Restaurant Intelligence 홈",
    it: "Home di Restaurant Intelligence", bn: "Restaurant Intelligence হোম",
  },
  "主导航": {
    en: "Main navigation", es: "Navegación principal", ja: "メインナビゲーション", ko: "주 메뉴",
    it: "Navigazione principale", bn: "প্রধান নেভিগেশন",
  },
  "NYC restaurant decision workspace": {
    zh: "纽约餐厅决策工作台", es: "Espacio de decisiones para restaurantes de NYC",
    ja: "NYC レストランの意思決定ワークスペース", ko: "뉴욕 레스토랑 의사결정 워크스페이스",
    it: "Spazio decisionale per ristoranti di NYC", bn: "NYC রেস্তোরাঁর সিদ্ধান্ত নেওয়ার জায়গা",
  },
  "Restaurant decisions, with the evidence attached.": {
    zh: "做餐厅决策，证据随附。", es: "Decisiones para restaurantes, con la evidencia a la vista.",
    ja: "レストランの意思決定に、根拠を添えて。", ko: "근거와 함께하는 레스토랑 의사결정.",
    it: "Decisioni per ristoranti, con le prove allegate.", bn: "প্রমাণসহ রেস্তোরাঁর সিদ্ধান্ত।",
  },
  "把 NYC 公开数据 pipeline 与非结构化市场信号放进同一个工作台。先选你要回答的问题， 每个答案都会带上它所依据的数据快照、规则和局限。": {
    en: "NYC public data and market signals in one workspace. Start with the question you need to answer; every answer comes with the data snapshot, rules and limits behind it.",
    es: "Datos públicos de NYC y señales de mercado en un solo lugar. Empiece por la pregunta que necesita responder; cada respuesta incluye la copia de datos, las reglas y los límites en que se basa.",
    ja: "NYC の公開データと市場シグナルを一つの画面に。まず答えたい問いを選んでください。どの答えにも、根拠となるデータ、ルール、限界が添えられます。",
    ko: "뉴욕 공공 데이터와 시장 신호를 한곳에 모았습니다. 답하고 싶은 질문부터 고르세요. 모든 답에는 근거가 된 데이터, 규칙, 한계가 함께 표시됩니다.",
    it: "Dati pubblici di NYC e segnali di mercato in un unico spazio. Parta dalla domanda a cui deve rispondere: ogni risposta riporta i dati, le regole e i limiti su cui si basa.",
    bn: "NYC-র সরকারি ডেটা আর বাজারের সংকেত এক জায়গায়। যে প্রশ্নের উত্তর দরকার, সেখান থেকে শুরু করুন; প্রতিটি উত্তরের সঙ্গে থাকে তার ডেটা, নিয়ম আর সীমাবদ্ধতা।",
  },
  "平台概况": {
    en: "Platform at a glance", es: "La plataforma en cifras", ja: "プラットフォーム概要",
    ko: "플랫폼 개요", it: "La piattaforma in breve", bn: "প্ল্যাটফর্ম এক নজরে",
  },
  "工具": { en: "Tools", es: "Herramientas", ja: "ツール", ko: "도구", it: "Strumenti", bn: "টুল" },
  "比较 · 风险 · 报告 · 趋势": {
    en: "Compare · Risk · Report · Trends", es: "Comparar · Riesgo · Informe · Tendencias",
    ja: "比較・リスク・レポート・トレンド", ko: "비교 · 위험 · 보고서 · 동향",
    it: "Confronto · Rischio · Report · Tendenze", bn: "তুলনা · ঝুঁকি · রিপোর্ট · প্রবণতা",
  },
  "证据路径": {
    en: "Evidence paths", es: "Fuentes de evidencia", ja: "根拠の種類", ko: "근거 경로",
    it: "Fonti di prova", bn: "প্রমাণের ধারা",
  },
  "公开数据集 + 市场信号": {
    en: "Public datasets + market signals", es: "Datos públicos + señales de mercado",
    ja: "公開データ＋市場シグナル", ko: "공공 데이터 + 시장 신호",
    it: "Dati pubblici + segnali di mercato", bn: "সরকারি ডেটা + বাজারের সংকেত",
  },
  "数据快照": {
    en: "Data snapshot", es: "Copia de datos", ja: "データスナップショット", ko: "데이터 스냅샷",
    it: "Copia dei dati", bn: "ডেটা স্ন্যাপশট",
  },
  "三个运营工具读同一份已验证快照": {
    en: "Three operational tools read one validated snapshot",
    es: "Tres herramientas leen la misma copia validada",
    ja: "3 つの業務ツールが同じ検証済みデータを使用", ko: "세 가지 도구가 같은 검증 데이터를 사용",
    it: "Tre strumenti leggono la stessa copia convalidata",
    bn: "তিনটি টুল একই যাচাই করা ডেটা ব্যবহার করে",
  },
  "Start from the question": {
    zh: "从问题开始", es: "Empiece por la pregunta", ja: "問いから始める", ko: "질문에서 시작하기",
    it: "Parta dalla domanda", bn: "প্রশ্ন দিয়ে শুরু করুন",
  },
  "你想回答哪个问题？": {
    en: "Which question do you need answered?", es: "¿Qué pregunta necesita responder?",
    ja: "どの問いに答えたいですか？", ko: "어떤 질문에 답하고 싶으세요?",
    it: "A quale domanda vuole rispondere?", bn: "কোন প্রশ্নের উত্তর চান?",
  },
  "这几家餐厅，谁的检查记录更扎实？": {
    en: "Which of these restaurants has the stronger inspection record?",
    es: "¿Cuál de estos restaurantes tiene mejor historial de inspecciones?",
    ja: "これらの店のうち、検査記録がしっかりしているのはどこ？",
    ko: "이 식당들 중 위생 점검 기록이 더 좋은 곳은?",
    it: "Quale di questi ristoranti ha il miglior storico di ispezioni?",
    bn: "এই রেস্তোরাঁগুলোর মধ্যে কার পরিদর্শনের রেকর্ড ভালো?",
  },
  "输入": { en: "Input", es: "Entrada", ja: "入力", ko: "입력", it: "Input", bn: "ইনপুট" },
  "得到": { en: "You get", es: "Obtiene", ja: "得られるもの", ko: "결과", it: "Ottiene", bn: "যা পাবেন" },
  "证据": { en: "Evidence", es: "Evidencia", ja: "根拠", ko: "근거", it: "Prove", bn: "প্রমাণ" },
  "2–4 家餐厅": {
    en: "2–4 restaurants", es: "2–4 restaurantes", ja: "2〜4 店舗", ko: "식당 2–4곳",
    it: "2–4 ristoranti", bn: "২–৪টি রেস্তোরাঁ",
  },
  "结论摘要、指标表与最佳值、分数趋势、重复违规、社区背景": {
    en: "Summary, metrics with best values marked, score trend, repeated violations, neighborhood context",
    es: "Resumen, métricas con el mejor valor marcado, tendencia de puntuación, infracciones repetidas, contexto del barrio",
    ja: "要約、最良値付きの指標表、スコア推移、繰り返しの違反、地域の背景",
    ko: "요약, 최고값이 표시된 지표, 점수 추이, 반복 위반, 동네 정보",
    it: "Sintesi, metriche con il valore migliore evidenziato, andamento del punteggio, violazioni ripetute, contesto del quartiere",
    bn: "সারসংক্ষেপ, সেরা মান চিহ্নিত মেট্রিক, স্কোরের ধারা, বারবার লঙ্ঘন, পাড়ার প্রেক্ষাপট",
  },
  "DOHMH 检查记录 · 2020 NTA · ACS 2024": {
    en: "DOHMH inspections · 2020 NTA · ACS 2024", es: "Inspecciones DOHMH · NTA 2020 · ACS 2024",
    ja: "DOHMH 検査記録・2020 NTA・ACS 2024", ko: "DOHMH 점검 기록 · 2020 NTA · ACS 2024",
    it: "Ispezioni DOHMH · NTA 2020 · ACS 2024", bn: "DOHMH পরিদর্শন · 2020 NTA · ACS 2024",
  },
  "审查这家餐厅，应该从哪里入手？": {
    en: "Where should a review of this restaurant start?",
    es: "¿Por dónde empezar a revisar este restaurante?", ja: "この店を確認するなら、どこから？",
    ko: "이 식당을 점검한다면 어디부터 봐야 할까?", it: "Da dove iniziare a valutare questo ristorante?",
    bn: "এই রেস্তোরাঁ যাচাই কোথা থেকে শুরু করবেন?",
  },
  "1 家餐厅": {
    en: "1 restaurant", es: "1 restaurante", ja: "1 店舗", ko: "식당 1곳", it: "1 ristorante",
    bn: "১টি রেস্তোরাঁ",
  },
  "0–100 分诊分数、风险档位、4 个组件各贡献了多少分": {
    en: "0–100 triage score, risk band, and the points each of 4 parts added",
    es: "Puntuación de 0 a 100, nivel de riesgo y los puntos que aporta cada una de sus 4 partes",
    ja: "0〜100 のトリアージスコア、リスク区分、4 つの要素それぞれの寄与点",
    ko: "0–100 우선순위 점수, 위험 등급, 4개 요소별 점수",
    it: "Punteggio da 0 a 100, fascia di rischio e i punti di ciascuna delle 4 componenti",
    bn: "০–১০০ ট্রায়াজ স্কোর, ঝুঁকির স্তর, আর ৪টি অংশের প্রতিটি কত পয়েন্ট যোগ করেছে",
  },
  "Rules v2 · 回测 14,717 家 · AUC 0.69": {
    en: "Rules v2 · back-tested on 14,717 restaurants · AUC 0.69",
    es: "Reglas v2 · validadas con 14.717 restaurantes · AUC 0,69",
    ja: "ルール v2・14,717 店で検証・AUC 0.69", ko: "규칙 v2 · 식당 14,717곳으로 검증 · AUC 0.69",
    it: "Regole v2 · verificate su 14.717 ristoranti · AUC 0,69",
    bn: "নিয়ম v2 · ১৪,৭১৭টি রেস্তোরাঁয় যাচাই · AUC 0.69",
  },
  "客户应该拿到什么，又不该被告知什么？": {
    en: "What should a client receive, and what should they not be told?",
    es: "¿Qué debe recibir un cliente y qué no se le debe afirmar?",
    ja: "顧客に何を渡し、何を言うべきでないか？", ko: "고객에게 무엇을 전하고, 무엇은 말하지 말아야 할까?",
    it: "Che cosa deve ricevere un cliente e che cosa non va affermato?",
    bn: "গ্রাহককে কী দেবেন, আর কী বলবেন না?",
  },
  "1–4 家餐厅，可选客户名与分析师备注": {
    en: "1–4 restaurants, optional client name and analyst notes",
    es: "1–4 restaurantes, nombre del cliente y notas opcionales",
    ja: "1〜4 店舗、顧客名と担当者メモは任意", ko: "식당 1–4곳, 고객명·분석 메모 선택",
    it: "1–4 ristoranti, nome del cliente e note facoltativi",
    bn: "১–৪টি রেস্তোরাঁ, ঐচ্ছিক গ্রাহকের নাম ও নোট",
  },
  "可打印 / 存为 PDF 的客户报告，三种模板": {
    en: "A client report to print or save as PDF, in three templates",
    es: "Un informe para imprimir o guardar en PDF, con tres plantillas",
    ja: "印刷・PDF 保存できる顧客レポート（3 種類のテンプレート）",
    ko: "인쇄하거나 PDF로 저장할 수 있는 보고서, 템플릿 3종",
    it: "Un report da stampare o salvare in PDF, con tre modelli",
    bn: "প্রিন্ট বা PDF করা যায় এমন রিপোর্ট, তিনটি টেমপ্লেটে",
  },
  "与上面两个工具相同的已验证指标": {
    en: "The same validated metrics as the two tools above",
    es: "Las mismas métricas validadas que las dos herramientas anteriores",
    ja: "上の 2 つのツールと同じ検証済み指標", ko: "위 두 도구와 같은 검증 지표",
    it: "Le stesse metriche convalidate dei due strumenti sopra",
    bn: "ওপরের দুটি টুলের মতো একই যাচাই করা মেট্রিক",
  },
  "这周有哪些市场信号值得细看？": {
    en: "Which market signals deserve a closer look this week?",
    es: "¿Qué señales del mercado merecen atención esta semana?",
    ja: "今週、詳しく見るべき市場シグナルは？", ko: "이번 주 자세히 볼 만한 시장 신호는?",
    it: "Quali segnali di mercato meritano attenzione questa settimana?",
    bn: "এই সপ্তাহে কোন বাজার সংকেত খুঁটিয়ে দেখা উচিত?",
  },
  "Market trend explorer": {
    zh: "市场趋势浏览", es: "Explorador de tendencias", ja: "市場トレンド", ko: "시장 동향 탐색",
    it: "Esplora le tendenze", bn: "বাজার প্রবণতা",
  },
  "无，按周汇总": {
    en: "None; summarized weekly", es: "Ninguna; resumen semanal", ja: "不要（週ごとに集計）",
    ko: "없음, 주간 요약", it: "Nessuno; sintesi settimanale", bn: "দরকার নেই; সাপ্তাহিক সারাংশ",
  },
  "候选主题排序、监测中的主题、每条信号的原始来源": {
    en: "Ranked candidate topics, topics being monitored, and the original source of every signal",
    es: "Temas candidatos ordenados, temas en seguimiento y la fuente original de cada señal",
    ja: "候補トピックの順位、監視中のトピック、各シグナルの出典",
    ko: "후보 주제 순위, 모니터링 중인 주제, 각 신호의 원본 출처",
    it: "Temi candidati in classifica, temi monitorati e la fonte originale di ogni segnale",
    bn: "প্রার্থী বিষয়ের তালিকা, নজরে থাকা বিষয়, আর প্রতিটি সংকেতের মূল উৎস",
  },
  "新闻 / RSS、菜单、Dining Out 供给；需求单独标注": {
    en: "News / RSS, menus, Dining Out supply; demand labeled separately",
    es: "Noticias / RSS, menús, oferta de Dining Out; la demanda se indica aparte",
    ja: "ニュース／RSS、メニュー、Dining Out の供給。需要は別に表示",
    ko: "뉴스/RSS, 메뉴, Dining Out 공급; 수요는 따로 표시",
    it: "Notizie / RSS, menu, offerta Dining Out; la domanda è indicata a parte",
    bn: "খবর / RSS, মেনু, Dining Out সরবরাহ; চাহিদা আলাদা করে দেখানো",
  },
  "新店开在哪个社区，还缺哪种菜系？": {
    en: "Which neighborhood for a new restaurant, and which cuisine is missing?",
    es: "¿En qué barrio abrir y qué cocina falta?", ja: "新店はどの地域に？足りない料理ジャンルは？",
    ko: "새 가게는 어느 동네에, 어떤 음식이 부족할까?",
    it: "In quale quartiere aprire e quale cucina manca?", bn: "নতুন দোকান কোন পাড়ায়, কোন খাবারের ঘাটতি?",
  },
  "可选目标菜系、行政区、各因子权重": {
    en: "Optional target cuisine, borough and factor weights",
    es: "Cocina, distrito y pesos de los factores, opcionales",
    ja: "対象の料理ジャンル、区、各要素の重み（任意）", ko: "목표 음식 종류, 자치구, 요소별 가중치(선택)",
    it: "Cucina, distretto e pesi dei fattori, facoltativi", bn: "ঐচ্ছিক খাবারের ধরন, বরো ও গুরুত্ব",
  },
  "197 个居住型社区排序、每个社区相对相似社区偏少的菜系": {
    en: "197 residential neighborhoods ranked, and the cuisines each has fewer of than similar neighborhoods",
    es: "197 barrios residenciales ordenados y las cocinas que escasean frente a barrios similares",
    ja: "居住地域 197 か所の順位と、類似地域に比べて少ない料理ジャンル",
    ko: "주거 지역 197곳 순위와, 비슷한 동네보다 부족한 음식 종류",
    it: "197 quartieri residenziali in classifica e le cucine meno presenti rispetto a quartieri simili",
    bn: "১৯৭টি আবাসিক পাড়ার ক্রম, আর মিল আছে এমন পাড়ার তুলনায় যে খাবার কম",
  },
  "ACS 2024 · LODES 就业 · MTA 地铁客流 · DOHMH 餐厅；需求只有代理指标": {
    en: "ACS 2024 · LODES jobs · MTA subway ridership · DOHMH restaurants; demand by proxy only",
    es: "ACS 2024 · empleos LODES · viajeros del metro MTA · restaurantes DOHMH; la demanda solo por indicadores aproximados",
    ja: "ACS 2024・LODES 雇用・MTA 地下鉄利用者・DOHMH 店舗。需要は代理指標のみ",
    ko: "ACS 2024 · LODES 일자리 · MTA 지하철 이용객 · DOHMH 식당; 수요는 대리 지표만",
    it: "ACS 2024 · posti di lavoro LODES · passeggeri metro MTA · ristoranti DOHMH; domanda solo tramite indicatori indiretti",
    bn: "ACS 2024 · LODES কর্মসংস্থান · MTA সাবওয়ে যাত্রী · DOHMH রেস্তোরাঁ; চাহিদা শুধু পরোক্ষ সূচকে",
  },
  "About · Method · Disclaimer": {
    zh: "关于 · 方法 · 免责声明", es: "Acerca de · Método · Aviso legal", ja: "概要・方法・免責事項",
    ko: "소개 · 방법 · 면책 조항", it: "Chi siamo · Metodo · Avvertenze", bn: "পরিচিতি · পদ্ধতি · দায়মুক্তি",
  },
  "About, method and disclaimer": {
    zh: "关于、方法与免责声明", es: "Acerca de, método y aviso legal", ja: "概要、方法、免責事項",
    ko: "소개, 방법, 면책 조항", it: "Chi siamo, metodo e avvertenze", bn: "পরিচিতি, পদ্ধতি ও দায়মুক্তি",
  },
  "· Evidence before assumptions.": {
    zh: "· 先有证据，再下判断。", es: "· Primero la evidencia, después las conclusiones.",
    ja: "・推測より先に証拠を。", ko: "· 가정보다 증거가 먼저입니다.", it: "· Prima le prove, poi le ipotesi.",
    bn: "· অনুমানের আগে প্রমাণ।",
  },
  "上次数据更新以来，发生了什么变化？": {
    en: "What changed since the last data update?",
    es: "¿Qué cambió desde la última actualización de datos?",
    ja: "前回のデータ更新から何が変わった？",
    ko: "지난 데이터 갱신 이후 무엇이 바뀌었나요?",
    it: "Che cosa è cambiato dall'ultimo aggiornamento dei dati?",
    bn: "শেষ ডেটা আপডেটের পর কী বদলেছে?",
  },
  "无，对比最近两次 DOHMH 快照": {
    en: "Nothing; compares the two latest DOHMH snapshots",
    es: "Nada; compara las dos últimas instantáneas de DOHMH",
    ja: "不要。最新 2 回の DOHMH スナップショットを比較",
    ko: "없음, 최근 두 차례 DOHMH 스냅샷 비교",
    it: "Nessuno; confronta le due istantanee DOHMH più recenti",
    bn: "কিছু লাগবে না; সর্বশেষ দুটি DOHMH স্ন্যাপশট তুলনা করে",
  },
  "新检查、评级升降、DOHMH 关停与重开、新许可证，按行政区汇总": {
    en: "New inspections, grade changes, DOHMH closures and reopenings, new permits, by borough",
    es: "Nuevas inspecciones, cambios de calificación, cierres y reaperturas de DOHMH, nuevos permisos, por distrito",
    ja: "新しい検査、評価の上下、DOHMH による閉鎖と再開、新規許可を区別に集計",
    ko: "새 점검, 등급 변동, DOHMH 폐쇄와 재개, 신규 허가를 자치구별로 집계",
    it: "Nuove ispezioni, variazioni di voto, chiusure e riaperture DOHMH, nuovi permessi, per distretto",
    bn: "নতুন পরিদর্শন, গ্রেডের ওঠানামা, DOHMH বন্ধ ও পুনরায় খোলা, নতুন পারমিট, বরো অনুযায়ী",
  },
  "DOHMH 检查记录两次快照逐条对比": {
    en: "Row-by-row comparison of two DOHMH inspection snapshots",
    es: "Comparación fila por fila de dos instantáneas de inspecciones de DOHMH",
    ja: "DOHMH 検査記録の 2 回のスナップショットを 1 件ずつ比較",
    ko: "DOHMH 점검 기록 두 스냅샷을 건별로 비교",
    it: "Confronto riga per riga di due istantanee delle ispezioni DOHMH",
    bn: "দুটি DOHMH পরিদর্শন স্ন্যাপশটের সারি ধরে তুলনা",
  },
  "ACS 2024 · 2020 NTA · DOHMH 餐厅；只看供给，不含需求": {
    en: "ACS 2024 · 2020 NTA · DOHMH restaurants; supply only, no demand",
    es: "ACS 2024 · NTA 2020 · restaurantes DOHMH; solo oferta, sin demanda",
    ja: "ACS 2024・2020 NTA・DOHMH 店舗。供給のみで需要は含まない",
    ko: "ACS 2024 · 2020 NTA · DOHMH 식당; 공급만, 수요 제외",
    it: "ACS 2024 · NTA 2020 · ristoranti DOHMH; solo offerta, senza domanda",
    bn: "ACS 2024 · 2020 NTA · DOHMH রেস্তোরাঁ; শুধু সরবরাহ, চাহিদা নয়",
  },
  "Two evidence paths": {
    zh: "两条证据路径", es: "Dos fuentes de evidencia", ja: "2 種類の根拠", ko: "두 가지 근거 경로",
    it: "Due fonti di prova", bn: "দুই ধরনের প্রমাণ",
  },
  "两条证据路径，分开陈述": {
    en: "Two kinds of evidence, kept apart", es: "Dos tipos de evidencia, siempre por separado",
    ja: "2 種類の根拠を分けて示す", ko: "두 종류의 근거를 구분해 제시",
    it: "Due tipi di prove, sempre separati", bn: "দুই ধরনের প্রমাণ, আলাদা করে",
  },
  "公开数据集 pipeline": {
    en: "Public dataset pipeline", es: "Datos públicos oficiales", ja: "公開データのパイプライン",
    ko: "공공 데이터 파이프라인", it: "Dati pubblici ufficiali", bn: "সরকারি ডেটার পাইপলাইন",
  },
  "Operational intelligence · 工具 01–03": {
    en: "Operational intelligence · tools 01–03", es: "Inteligencia operativa · herramientas 01–03",
    ja: "業務インテリジェンス・ツール 01〜03", ko: "운영 인텔리전스 · 도구 01–03",
    it: "Intelligence operativa · strumenti 01–03", bn: "অপারেশনাল তথ্য · টুল ০১–০৩",
  },
  "官方检查记录经过验证、去重和版本化后发布到 Supabase。比较、风险和报告读同一份快照， 所以三处的数字一致，并且都能追溯到同一个 snapshot ID。": {
    en: "Official inspection records are validated, de-duplicated and versioned before publishing. Comparison, risk and report read the same snapshot, so their numbers match and trace back to one snapshot ID.",
    es: "Los registros oficiales se validan, se depuran y se versionan antes de publicarse. Comparación, riesgo e informe leen la misma copia, así que sus cifras coinciden y remiten a un mismo identificador.",
    ja: "公式の検査記録は検証・重複除去・バージョン管理を経て公開されます。比較・リスク・レポートは同じデータを読むため、数字が一致し、同じスナップショット ID までさかのぼれます。",
    ko: "공식 점검 기록은 검증·중복 제거·버전 관리를 거쳐 게시됩니다. 비교, 위험, 보고서 도구가 같은 스냅샷을 읽으므로 숫자가 일치하고 같은 스냅샷 ID로 추적됩니다.",
    it: "I registri ufficiali vengono convalidati, deduplicati e versionati prima della pubblicazione. Confronto, rischio e report leggono la stessa copia, quindi i numeri coincidono e risalgono allo stesso identificativo.",
    bn: "সরকারি পরিদর্শনের রেকর্ড যাচাই, পুনরাবৃত্তি বাদ আর সংস্করণ করে প্রকাশ করা হয়। তুলনা, ঝুঁকি ও রিপোর্ট একই স্ন্যাপশট পড়ে, তাই সংখ্যা মেলে এবং একই স্ন্যাপশট ID-তে ফেরা যায়।",
  },
  "非数据集市场信号": {
    en: "Market signals beyond datasets", es: "Señales de mercado fuera de los datos oficiales",
    ja: "データセット外の市場シグナル", ko: "데이터셋 밖의 시장 신호",
    it: "Segnali di mercato oltre i dati ufficiali", bn: "ডেটাসেটের বাইরের বাজার সংকেত",
  },
  "Market intelligence · 工具 04": {
    en: "Market intelligence · tool 04", es: "Inteligencia de mercado · herramienta 04",
    ja: "市場インテリジェンス・ツール 04", ko: "시장 인텔리전스 · 도구 04",
    it: "Intelligence di mercato · strumento 04", bn: "বাজার তথ্য · টুল ০৪",
  },
  "Live + snapshot fallback": {
    zh: "实时 + 快照备份", es: "En vivo + copia de respaldo", ja: "ライブ＋スナップショット予備",
    ko: "실시간 + 스냅샷 대체", it: "In tempo reale + copia di riserva", bn: "লাইভ + স্ন্যাপশট ব্যাকআপ",
  },
  "从一般市场 feed 发现候选主题，经人工审阅后进入跨周监测。注意力、供给、菜单和需求始终分开， 信号强度不等于商业机会。": {
    en: "Candidate topics come from general market feeds and enter week-over-week monitoring after human review. Attention, supply, menus and demand stay separate; a strong signal is not a business opportunity.",
    es: "Los temas candidatos salen de fuentes generales del mercado y pasan a seguimiento semanal tras revisión humana. Atención, oferta, menús y demanda se mantienen separados; una señal fuerte no es una oportunidad de negocio.",
    ja: "候補トピックは一般的な市場フィードから見つけ、人の確認を経て週次の監視に入ります。注目度・供給・メニュー・需要は常に分けて扱い、シグナルの強さは商機を意味しません。",
    ko: "후보 주제는 일반 시장 피드에서 찾아 사람이 검토한 뒤 주간 모니터링에 들어갑니다. 관심도, 공급, 메뉴, 수요는 항상 구분하며, 신호가 강하다고 사업 기회인 것은 아닙니다.",
    it: "I temi candidati nascono da fonti di mercato generali ed entrano nel monitoraggio settimanale dopo una revisione umana. Attenzione, offerta, menu e domanda restano separati; un segnale forte non è un'opportunità di business.",
    bn: "প্রার্থী বিষয় আসে সাধারণ বাজারের ফিড থেকে, মানুষের যাচাইয়ের পর সাপ্তাহিক নজরে যায়। মনোযোগ, সরবরাহ, মেনু আর চাহিদা আলাদা থাকে; জোরালো সংকেত মানেই ব্যবসার সুযোগ নয়।",
  },
  "数据从哪里来": {
    en: "Where the data comes from", es: "De dónde vienen los datos", ja: "データの出どころ",
    ko: "데이터는 어디서 오나", it: "Da dove vengono i dati", bn: "ডেটা কোথা থেকে আসে",
  },
  "来源": { en: "Source", es: "Fuente", ja: "出典", ko: "출처", it: "Fonte", bn: "উৎস" },
  "标识": { en: "ID", es: "ID", ja: "ID", ko: "ID", it: "ID", bn: "ID" },
  "用于": { en: "Used for", es: "Uso", ja: "用途", ko: "용도", it: "Uso", bn: "ব্যবহার" },
  "检查分数、评级、违规代码，三个运营工具的核心": {
    en: "Scores, grades and violation codes; the core of the three operational tools",
    es: "Puntuaciones, calificaciones y códigos de infracción; la base de las tres herramientas",
    ja: "スコア、評価、違反コード。3 つの業務ツールの中核", ko: "점수, 등급, 위반 코드; 세 도구의 핵심",
    it: "Punteggi, voti e codici di violazione; la base dei tre strumenti",
    bn: "স্কোর, গ্রেড আর লঙ্ঘনের কোড; তিনটি টুলের মূল ভিত্তি",
  },
  "把餐厅匹配到社区（NTA）": {
    en: "Matching restaurants to neighborhoods (NTA)", es: "Asignar restaurantes a barrios (NTA)",
    ja: "店舗を地域（NTA）に対応付け", ko: "식당을 동네(NTA)에 연결",
    it: "Collegare i ristoranti ai quartieri (NTA)", bn: "রেস্তোরাঁকে পাড়ার (NTA) সঙ্গে মেলানো",
  },
  "把 tract 级 ACS 指标加总到 NTA": {
    en: "Adding tract-level ACS figures up to NTAs", es: "Sumar las cifras ACS por sector censal a cada NTA",
    ja: "国勢調査区単位の ACS 指標を NTA に集計", ko: "센서스 구역 단위 ACS 수치를 NTA로 합산",
    it: "Sommare i dati ACS per sezione censuaria a livello di NTA", bn: "ট্র্যাক্ট পর্যায়ের ACS সংখ্যা NTA-তে যোগ করা",
  },
  "人口、租房比例、通勤方式、教育程度（可加总指标）": {
    en: "Population, renters, commuting, education (additive measures)",
    es: "Población, inquilinos, desplazamientos, educación (medidas sumables)",
    ja: "人口、賃貸比率、通勤手段、学歴（合算可能な指標）", ko: "인구, 세입자 비율, 통근 수단, 학력(합산 가능한 지표)",
    it: "Popolazione, affittuari, spostamenti, istruzione (misure sommabili)",
    bn: "জনসংখ্যা, ভাড়াটে, যাতায়াত, শিক্ষা (যোগ করা যায় এমন মাপ)",
  },
  "户外餐饮匹配与供给动量": {
    en: "Outdoor dining matches and supply momentum", es: "Licencias al aire libre y evolución de la oferta",
    ja: "屋外飲食の照合と供給の勢い", ko: "야외 식사 매칭과 공급 추세",
    it: "Licenze dehors e andamento dell'offerta", bn: "বাইরে বসার লাইসেন্স মিল ও সরবরাহের গতি",
  },
  "NYC 餐饮媒体 feeds": {
    en: "NYC food media feeds", es: "Medios gastronómicos de NYC", ja: "NYC の飲食メディア",
    ko: "뉴욕 외식 미디어", it: "Media gastronomici di NYC", bn: "NYC খাবার বিষয়ক মিডিয়া",
  },
  "市场趋势的候选主题与可追溯证据": {
    en: "Candidate market topics with traceable evidence", es: "Temas de tendencia con evidencia rastreable",
    ja: "市場トレンドの候補と追跡できる根拠", ko: "추적 가능한 근거가 있는 시장 동향 후보",
    it: "Temi di tendenza con prove tracciabili", bn: "যাচাইযোগ্য প্রমাণসহ বাজারের প্রার্থী বিষয়",
  },
  "Reading rules": {
    zh: "读数规则", es: "Cómo leer los datos", ja: "数字の読み方", ko: "읽는 법",
    it: "Come leggere i dati", bn: "পড়ার নিয়ম",
  },
  "读数之前的四条规则": {
    en: "Four rules before you read a number", es: "Cuatro reglas antes de leer una cifra",
    ja: "数字を読む前の 4 つのルール", ko: "숫자를 읽기 전 네 가지 규칙",
    it: "Quattro regole prima di leggere un numero", bn: "সংখ্যা পড়ার আগে চারটি নিয়ম",
  },
  "检查分数越低越好": {
    en: "Lower inspection scores are better", es: "En la inspección, menos puntos es mejor",
    ja: "検査スコアは低いほど良い", ko: "점검 점수는 낮을수록 좋습니다",
    it: "Nelle ispezioni, meno punti è meglio", bn: "পরিদর্শনের স্কোর যত কম, তত ভালো",
  },
  "A 档是 0–13 分，C 档是 28 分及以上。": {
    en: "An A is 0–13 points; a C is 28 points or more.", es: "Una A es de 0 a 13 puntos; una C, 28 o más.",
    ja: "A は 0〜13 点、C は 28 点以上。", ko: "A는 0–13점, C는 28점 이상입니다.",
    it: "Una A va da 0 a 13 punti; una C da 28 in su.", bn: "A মানে ০–১৩ পয়েন্ট; C মানে ২৮ বা তার বেশি।",
  },
  "缺失就是缺失": {
    en: "Missing means missing", es: "Lo que falta, falta", ja: "欠損は欠損のまま", ko: "없는 값은 없는 값",
    it: "Ciò che manca, manca", bn: "না থাকলে না-ই",
  },
  "缺失值显示为“—”，从不被当作 0 参与计算。": {
    en: "Missing values show as “—” and are never counted as 0.",
    es: "Los valores que faltan se muestran como «—» y nunca cuentan como 0.",
    ja: "欠損値は「—」と表示し、0 として計算に使うことはありません。",
    ko: "없는 값은 “—”로 표시하며 0으로 계산하지 않습니다.",
    it: "I valori mancanti appaiono come «—» e non contano mai come 0.",
    bn: "না থাকা মান “—” দেখায়, কখনো ০ ধরে হিসাব হয় না।",
  },
  "分诊不是结论": {
    en: "Triage is not a verdict", es: "Priorizar no es juzgar", ja: "優先順位は結論ではない",
    ko: "우선순위는 결론이 아닙니다", it: "Una priorità non è un verdetto", bn: "অগ্রাধিকার মানে রায় নয়",
  },
  "风险分数用于安排审查顺序，不代表食品安全判断。": {
    en: "The risk score sets the order of review; it is not a food safety finding.",
    es: "La puntuación de riesgo ordena las revisiones; no es un dictamen de seguridad alimentaria.",
    ja: "リスクスコアは確認の順番を決めるもので、食品安全の判定ではありません。",
    ko: "위험 점수는 점검 순서를 정할 뿐, 식품 안전 판정이 아닙니다.",
    it: "Il punteggio di rischio stabilisce l'ordine delle verifiche; non è un giudizio sulla sicurezza alimentare.",
    bn: "ঝুঁকির স্কোর যাচাইয়ের ক্রম ঠিক করে; এটা খাদ্য নিরাপত্তার রায় নয়।",
  },
  "信号不等于机会": {
    en: "A signal is not an opportunity", es: "Una señal no es una oportunidad", ja: "シグナルは商機ではない",
    ko: "신호는 기회가 아닙니다", it: "Un segnale non è un'opportunità", bn: "সংকেত মানেই সুযোগ নয়",
  },
  "趋势工具只陈述证据强度，商业判断留给人。": {
    en: "The trend tool states how strong the evidence is; business judgment stays with people.",
    es: "La herramienta de tendencias indica la fuerza de la evidencia; la decisión de negocio es humana.",
    ja: "トレンドツールは根拠の強さを示すだけで、経営判断は人が行います。",
    ko: "동향 도구는 근거의 강도만 보여 주며, 사업 판단은 사람이 합니다.",
    it: "Lo strumento delle tendenze indica la forza delle prove; la decisione resta alle persone.",
    bn: "প্রবণতা টুল শুধু প্রমাণের জোর বলে; ব্যবসার সিদ্ধান্ত মানুষের।",
  },
  "NYC Restaurant Intelligence & Business Analytics Platform": {
    zh: "纽约餐厅情报与商业分析平台",
    es: "Plataforma de inteligencia y análisis para restaurantes de NYC",
    ja: "NYC レストラン情報・ビジネス分析プラットフォーム", ko: "뉴욕 레스토랑 인텔리전스 · 비즈니스 분석 플랫폼",
    it: "Piattaforma di intelligence e analisi per ristoranti di NYC",
    bn: "NYC রেস্তোরাঁ তথ্য ও ব্যবসা বিশ্লেষণ প্ল্যাটফর্ম",
  },
};

// Templated strings rendered by scripts, e.g. "2 of 4 selected". Each language gets a function
// of the captured groups. Add patterns here as the tool pages are translated.
export const PATTERNS = [];
