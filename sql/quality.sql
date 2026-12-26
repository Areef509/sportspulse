DELETE FROM quality_results;
INSERT INTO quality_results(season,check_name,failed,severity)
SELECT 2025,'duplicate_event_keys',count(*)-count(DISTINCT(game_id,eventnum)),'warn' FROM bronze_nbastats_2024
UNION ALL SELECT 2026,'duplicate_event_keys',count(*)-count(DISTINCT(game_id,number_event)),'error' FROM bronze_pbp_2026
UNION ALL SELECT 2026,'null_identifiers',count(*) FILTER(WHERE game_id IS NULL OR number_event IS NULL),'error' FROM bronze_pbp_2026
UNION ALL SELECT 2026,'invalid_timestamps',count(*) FILTER(WHERE game_date::date NOT BETWEEN '2025-10-01' AND '2026-04-30' OR game_date IS NULL),'error' FROM bronze_pbp_2026
UNION ALL SELECT 2026,'missing_game_reference',count(*),'error' FROM bronze_possessions_2026 p WHERE NOT EXISTS(SELECT 1 FROM games g WHERE g.game_id=p.game_id::bigint)
UNION ALL SELECT 2026,'invalid_statistics',count(*),'error' FROM lineup_stints WHERE pts<0 OR poss<0 OR secs<0
UNION ALL SELECT 2026,'lineup_not_five',count(*),'warn' FROM lineup_stints WHERE cardinality(string_to_array(lineup,','))<>5
UNION ALL SELECT 2026,'score_mismatch_possessions',count(*),'warn' FROM gold_team_game t WHERE season=2026 AND pts IS DISTINCT FROM (SELECT sum(pts) FROM possessions p WHERE p.game_id=t.game_id AND p.team=t.team)
UNION ALL SELECT 2026,'score_mismatch_lineups',count(*),'warn' FROM gold_team_game t WHERE season=2026 AND pts IS DISTINCT FROM (SELECT sum(pts) FROM lineup_stints l WHERE l.game_id=t.game_id AND l.team=t.team);
