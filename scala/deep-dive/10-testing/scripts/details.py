"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "forgotten": [("scalatest_failing_effect_green", "ScalaTest: упавший IO и ZIO — зелёные, обычный провал виден"),
                  ("munit_failing_effect_green", "MUnit: упавший IO зелёный, обычный провал виден"),
                  ("effect_aware_red_on_named_error", "munit-cats-effect, Weaver, zio-test: та же названная ошибка — красный"),
                  ("controls_pass", "контрольные тесты выполнены и зелёные"),
                  ("failed_check_in_successful_effect_red", "Weaver и zio-test: отрицательная проверка в успешном эффекте — красный")],
    "properties": [("correct_passes", "верная реализация: 2000 примеров"),
                   ("example_misses_bug", "пример ошибку не видит"),
                   ("correct_accepts_covered_orders", "верный резерв: покрытый заказ принят, остаток уменьшен по SKU"),
                   ("always_left_passes_non_negative", "«всегда Left» проходит инвариант неотрицательности"),
                   ("always_left_fails_acceptance", "«всегда Left» падает на свойстве приёма"),
                   ("property_finds_bug", "свойство находит повтор SKU"),
                   ("seed_reproduces", "одно зерно — один контрпример"),
                   ("shrink_leaves_generator", "шринк даёт значение вне генератора"),
                   ("no_shrink_stays_in_generator", "forAllNoShrink оставляет значение из генератора"),
                   ("rare_filter_exhausts", "редкий suchThat исчерпывает попытки")],
    "virtual_time": [("ce_day_runs_virtually", "CE: сутки ожидания и дедлайн за доли секунды, часы верны"),
                     ("ce_non_termination_detected", "CE: зависание распознано"),
                     ("ce_real_sleep_red", "CE: без TestControl — красный по таймауту"),
                     ("zio_adjust_runs", "ZIO: TestClock.adjust прогоняет сутки"),
                     ("zio_no_adjust_red", "ZIO: без adjust — красный по таймауту")],
    "parallel": [("speed_suites_complete", "все 40 тестов каждого скоростного набора выполнены и зелёные"),
                 ("munit_sequential", "munit-cats-effect: последовательно, от 1,8 с"),
                 ("weaver_parallel", "Weaver: параллельно, меньше 0,5 с"),
                 ("zio_parallel", "zio-test: параллельно, вдвое и более быстрее MUnit"),
                 ("shared_state_breaks_in_parallel", "общее состояние: Weaver красный, MUnit зелёный"),
                 ("max_parallelism_1_fixes", "maxParallelism = 1: зелёный")],
    "doubles": [("all_16_cells_as_expected", "все 16 ячеек таблицы совпали, у красных — ожидаемая причина"),
                ("controls_pass", "верный код: все четыре проверки зелёные"),
                ("mock_red_on_refactor_fakes_green", "рефакторинг: мок красный (незаглушённый saveAll), фейки зелёные"),
                ("lost_state_needs_value_check", "потерянное состояние: мок с any() зелёный, проверка значения и фейк-состояние красные"),
                ("save_first_needs_order_check", "сохранение раньше списания: фейк-состояние зелёный, проверка порядка красная"),
                ("unstubbed_mock_red", "незаглушённый мок эффекта — красный")],
    "real_db": [("analysis_passes_good", "analysis: верный запрос зелёный"),
                ("analysis_rejects_type", "analysis: неверный тип столбца красный"),
                ("analysis_rejects_column", "analysis: опечатка в столбце красная"),
                ("analysis_allows_option_on_not_null", "analysis: Option на NOT NULL проходит"),
                ("rollback_leaves_no_row", "откат: две вставки прошли, строки нет на новом соединении"),
                ("no_rollback_collides_23505", "без отката вторая вставка в том же сценарии — SQLSTATE 23505")],
    "spark": [("planner_choice_before_run", "выбор планировщика до запуска: broadcast"),
              ("result_and_final_plan_broadcast", "результат одного DataFrame и дерево финального плана: broadcast"),
              ("result_and_final_plan_sort_merge", "без broadcast: результат и дерево финального плана — sort-merge"),
              ("plan_assertion_can_fail", "контроль: проверка плана умеет падать")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
