"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "comparability": [("default_share_in_range", "по умолчанию совпадает от 85 до 97% словаря"),
                      ("stop_list_differs", "списки стоп-слов разные"),
                      ("tokenizer_differs", "токенизаторы разные"),
                      ("stopwords_after_stemming", "Manticore применяет стоп-слова после стемминга"),
                      ("unstemmed_recovers_word", "stopwords_unstemmed возвращает слово"),
                      ("reconciled_above_99", "выровненная настройка — выше 99%")],
    "morphology": [("plain_finds_less", "без морфологии находит меньше"),
                   ("libstemmer_stop_matches_reference", "libstemmer_ru со стоп-словами совпал с эталоном"),
                   ("without_stop_loses_query", "без стоп-слов запрос со стоп-словом находит меньше"),
                   ("stem_differs_from_libstemmer", "stem_ru расходится с libstemmer_ru"),
                   ("lemma_links_child_children", "лемматизатор связывает «ребёнок» и «дети»"),
                   ("lemma_loses_people", "лемматизатор теряет «люди»"),
                   ("default_operator_is_or", "оператор по умолчанию — OR")],
    "latency": [("one_segment_both", "один сегмент у обоих"),
                ("counts_match_all_queries", "число найденных совпало на всех запросах"),
                ("opensearch_warms_up", "первый проход OpenSearch медленнее устойчивого в полтора раза и более"),
                ("manticore_warms_less", "Manticore прогревается меньше"),
                ("simple_classes_within_factor_3", "простые запросы: медианы различаются меньше чем втрое"),
                ("manticore_faster_on_rare", "на редком слове быстрее Manticore"),
                ("opensearch_faster_on_frequent", "на частом слове быстрее OpenSearch"),
                ("simple_p95_under_10ms", "простые запросы: p95 ниже 10 мс"),
                ("opensearch_faster_on_or_five", "OR из пяти слов: OpenSearch быстрее вдвое и более"),
                ("bm25_speeds_or_five", "bm25 ускоряет OR в Manticore"),
                ("exact_count_costs_on_or_five", "на OR точный счёт замедляет OpenSearch"),
                ("no_errors_in_timing", "в замерах нет неуспешных ответов"),
                ("manticore_totals_exact", "Manticore считает найденных точно"),
                ("comparable_opensearch_faster_on_frequent", "сопоставимая конфигурация: на частом слове OpenSearch быстрее вдвое и более"),
                ("comparable_others_within_factor_2", "сопоставимая конфигурация: остальные классы — меньше чем вдвое"),
                ("comparable_or_five_opensearch_faster", "сопоставимая конфигурация: на OR быстрее OpenSearch"),
                ("bm25f_closer_on_big_frequent", "на большом корпусе bm25f ближе к OpenSearch в топ-10 частого слова"),
                ("bm25f_costs_on_frequent", "вперемежку bm25f медленнее ранкера по умолчанию на частом слове")],
    "ranking": [("default_frequent_low", "ранкер по умолчанию: топ-10 частого слова совпадает меньше чем наполовину"),
                ("bm25_no_closer", "bm25 не ближе"),
                ("bm25f_frequent_high", "bm25f(1.2, 0.75) с длинами полей: больше 70%"),
                ("bm25f_closer_everywhere", "и не хуже ни в одном классе"),
                ("phrase_same_order_of_set", "фразы совпадают почти полностью"),
                ("phrase_mostly_fit_top10", "большинство фраз находит не больше десяти документов"),
                ("bm25f_top1_better_on_frequent", "bm25f чаще совпадает в первой позиции на частом слове")],
    "resources": [("manticore_idle_lower", "в простое Manticore меньше кучи 2 ГБ"),
                  ("manticore_lower_than_small_heap", "и меньше кучи 512 МБ"),
                  ("small_heap_answers", "OpenSearch с кучей 512 МБ отвечает"),
                  ("manticore_load_memory_lower", "под запросами Manticore меньше"),
                  ("disk_same_order", "диск — один порядок"),
                  ("load_same_order", "загрузка — один порядок")],
    "query_model": [("mysql_matches_http", "MySQL-клиент и HTTP дают один результат"),
                    ("both_have_basics", "подсветка, нечёткий поиск, фраза, фильтр, terms — у обоих"),
                    ("json_lacks_nested_and_sub_agg", "в JSON API нет nested и вложенной агрегации"),
                    ("sql_covers_both", "SQL закрывает оба случая с теми же значениями, что OpenSearch"),
                    ("es_compat_partial", "интерфейс Elasticsearch — частично")],
    "durability": [("opensearch_keeps_acked", "OpenSearch сохранил подтверждённое"),
                   ("manticore_keeps_acked", "Manticore сохранил подтверждённое"),
                   ("writes_were_interrupted", "запись прервана сбоем у обоих")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
