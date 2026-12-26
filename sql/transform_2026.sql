DELETE FROM shots WHERE game_id IN(SELECT game_id FROM games WHERE season=2026);
DELETE FROM game_events WHERE game_id IN(SELECT game_id FROM games WHERE season=2026);
DELETE FROM possessions; DELETE FROM lineup_stints; DELETE FROM games WHERE season=2026;
INSERT INTO games(game_id,game_date,home,away,season,home_score,away_score) SELECT game_id::bigint,min(game_date)::date,min(team_home),min(team_away),2026,max(hs::numeric),max(vs::numeric) FROM bronze_pbp_2026 GROUP BY 1;
INSERT INTO players SELECT DISTINCT ON(1) split_part(player1_name,' ',1)::bigint,substr(player1_name,strpos(player1_name,' ')+1) FROM bronze_pbp_2026 WHERE player1_name ~ '^[0-9]+ ' ON CONFLICT DO NOTHING;
INSERT INTO game_events SELECT game_id::bigint,number_event::numeric,msg_type::numeric::int,period::numeric::int,clock,description,nullif(split_part(player1_name,' ',1),'')::bigint FROM bronze_pbp_2026;
INSERT INTO shots SELECT game_id::bigint,number_event::numeric::int,split_part(player1_name,' ',1)::bigint,t.team_id,left(action_type,1)::int,shot_result='Made',NULL,NULL FROM bronze_pbp_2026 b LEFT JOIN teams t ON t.abb=b.team_abb WHERE is_field_goal::numeric=1;
INSERT INTO possessions SELECT game_id::bigint,period::numeric::int,team_poss,poss_num_team::numeric::int,opp,pts_poss::numeric::int FROM bronze_possessions_2026;
INSERT INTO lineup_stints SELECT game_id::bigint,team,period::numeric::int,stint::numeric::int,lineup_team,secs_played::numeric,poss_team::numeric::int,pts_team::numeric::int,poss_opp::numeric::int,pts_opp::numeric::int FROM bronze_lineup_stats_2026;
