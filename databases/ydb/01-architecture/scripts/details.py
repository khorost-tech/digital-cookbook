"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    if isinstance(v, bool):
        return "да" if v else "нет"
    if isinstance(v, list):
        return ", ".join(map(str, v)) if v else "нет"
    return str(v)


TITLES = {
    "control": [("rows_loaded_split_on", "в таблицу с автоделением загружены все строки"),
                ("rows_loaded_split_off", "в таблицу без автоделения — тоже")],
    "tablets": [("four_partitions", "UNIFORM_PARTITIONS = 4 дал 4 партиции"), ("tablet_per_partition_4", "у каждой своя таблетка"),
                ("one_partition", "без деления — одна партиция"), ("tablet_per_partition_1", "и одна таблетка"),
                ("tablet_types", "тип таблеток")],
    "restart": [("same_tablet_ids", "после перезапуска узла те же таблетки"), ("generation_increased", "поколение каждой выросло")],
    "split": [("every_partition_under_threshold", "16 МБ при пороге 1 МБ: каждая партиция не больше порога"),
              ("partitions_at_least_data_over_threshold", "партиций не меньше, чем объём на порог"),
              ("split_off_partitions", "без автоделения — партиций")],
    "storage": [("erasure", "схема избыточности групп"), ("pdisks", "PDisk")],
    "geometry": [("erasure", "кластер: схема избыточности групп"), ("pdisks", "PDisk"), ("database_nodes", "вычислительных узлов базы"),
                 ("zone_is_realm_in_every_group", "узлы az-0 — целое кольцо в каждой группе")],
    "disaggregation": [("scaled_to_two", "добавлен второй вычислительный узел"),
                       ("snapshot_before_kill_complete", "перед отказом узел известен у всех таблеток таблицы"),
                       ("dead_node_tablets_moved", "таблетки удалённого узла поднялись на другом"),
                       ("other_tablets_stayed", "таблетки другого узла остались на месте"),
                       ("same_tablets_after_node_loss", "те же таблетки"), ("rows_intact", "строки на месте")],
    "az_loss": [("isolation_blocks_zone_traffic", "трафик зоны az-0 заблокирован в обе стороны"),
                ("traffic_outside_zone_open", "между подами вне зоны — открыт"),
                ("isolation_lasted_full_period", "изоляция длилась не меньше 60 с"),
                ("all_zone_vdisks_not_ready", "хранилище видит неготовыми все VDisk зоны"),
                ("zone_down_until_release", "и видит так во всех успешных опросах до снятия изоляции"),
                ("observation_gaps_within_10s", "разрывы между опросами — не больше 10 с"),
                ("other_vdisks_ready_throughout", "VDisk других зон всё время READY"),
                ("writes_acked_during_confirmed_outage", "записи подтверждаются, пока все VDisk зоны неготовы"),
                ("ack_gaps_within_10s", "без пауз дольше 10 с"),
                ("acked_writes_present", "все подтверждённые записи на месте"), ("recovered", "VDisk зоны вернулись в READY")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
