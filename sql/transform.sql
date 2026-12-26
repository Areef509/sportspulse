INSERT INTO teams SELECT DISTINCT ON(team_id) team_id::bigint,team_name FROM bronze_shotdetail_2024 ON CONFLICT DO NOTHING;
INSERT INTO players SELECT DISTINCT ON(player_id) player_id::bigint,player_name FROM bronze_shotdetail_2024 ON CONFLICT DO NOTHING;
INSERT INTO games SELECT DISTINCT ON(game_id) game_id::bigint,to_date(game_date,'YYYYMMDD'),htm,vtm FROM bronze_shotdetail_2024 ON CONFLICT DO NOTHING;
INSERT INTO game_events SELECT game_id::bigint,eventnum::int,eventmsgtype::int,period::int,pctimestring,
 concat_ws(' | ',homedescription,neutraldescription,visitordescription),nullif(player1_id,'0')::bigint
 FROM bronze_nbastats_2024 b WHERE EXISTS(SELECT 1 FROM games g WHERE g.game_id=b.game_id::bigint) ON CONFLICT DO NOTHING;
INSERT INTO shots SELECT game_id::bigint,game_event_id::int,player_id::bigint,team_id::bigint,left(shot_type,1)::int,shot_made_flag='1',loc_x::int,loc_y::int FROM bronze_shotdetail_2024 ON CONFLICT DO NOTHING;
UPDATE teams t SET abb=a.abb FROM (SELECT DISTINCT player1_team_id::numeric::bigint id,player1_team_abbreviation abb FROM bronze_nbastats_2024 WHERE player1_team_abbreviation<>'') a WHERE a.id=t.team_id;
UPDATE games g SET away_score=s.a,home_score=s.h FROM (SELECT game_id::bigint id,max(split_part(score,' - ',1)::int) a,max(split_part(score,' - ',2)::int) h FROM bronze_nbastats_2024 WHERE score<>'' GROUP BY 1) s WHERE s.id=g.game_id;
