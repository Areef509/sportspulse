-- overview
SELECT season,count(*) games,min(game_date)::text first_game,max(game_date)::text last_game,(SELECT count(*) FROM shots s JOIN games x USING(game_id) WHERE x.season=g.season) shots FROM games g GROUP BY season ORDER BY season;
-- top_players
SELECT name,sum(fg_points) fg_points,count(*) games,RANK() OVER(ORDER BY sum(fg_points) DESC) rank FROM gold_player_game JOIN players USING(player_id) WHERE season=%(season)s GROUP BY player_id,name ORDER BY rank LIMIT 15;
-- player_efficiency
SELECT name,sum(fga) fga,round(100*(sum(fgm)+0.5*sum(fg3m))/sum(fga),1) efg_pct FROM gold_player_game JOIN players USING(player_id) WHERE season=%(season)s GROUP BY player_id,name HAVING sum(fga)>=500 ORDER BY efg_pct DESC LIMIT 15;
-- team_scoring
SELECT team,count(*) games,round(avg(pts),1) ppg,round(avg(opp_pts),1) opp_ppg,count(*) FILTER(WHERE pts>opp_pts) wins,DENSE_RANK() OVER(ORDER BY avg(pts) DESC) rank FROM gold_team_game WHERE season=%(season)s GROUP BY team ORDER BY rank;
-- home_away
SELECT venue,round(avg(pts),2) ppg,round(100.0*avg((pts>opp_pts)::int),1) win_pct FROM gold_team_game WHERE season=%(season)s GROUP BY venue;
-- possession_efficiency
SELECT team,count(*) possessions,round(100.0*sum(pts)/count(*),1) pts_per_100 FROM possessions JOIN games USING(game_id) WHERE season=%(season)s GROUP BY team ORDER BY pts_per_100 DESC;
-- lineups
SELECT team,lineup,sum(poss) poss,round(100.0*sum(pts)/nullif(sum(poss),0)-100.0*sum(pts_opp)/nullif(sum(poss_opp),0),1) net_rating FROM lineup_stints JOIN games USING(game_id) WHERE season=%(season)s GROUP BY team,lineup HAVING sum(poss)>=200 AND sum(poss_opp)>0 ORDER BY net_rating DESC LIMIT 15;
-- rolling
WITH l AS(SELECT player_id FROM gold_player_game WHERE season=%(season)s GROUP BY 1 ORDER BY sum(fg_points) DESC LIMIT 1)
SELECT name,game_date::text,fg_points,round(avg(fg_points) OVER w,1) rolling5,fg_points-lag(fg_points) OVER(ORDER BY game_date) change FROM gold_player_game JOIN l USING(player_id) JOIN players USING(player_id) WHERE season=%(season)s WINDOW w AS(ORDER BY game_date ROWS 4 PRECEDING) ORDER BY game_date DESC LIMIT 10;
-- season_compare
WITH a AS(SELECT player_id,season,avg(fg_points) p,count(*) n FROM gold_player_game GROUP BY 1,2 HAVING count(*)>=40)
SELECT name,round(o.p,1) fgppg_2025,round(c.p,1) fgppg_2026,round(c.p-o.p,1) change FROM a o JOIN a c ON c.player_id=o.player_id AND o.season=2025 AND c.season=2026 JOIN players ON players.player_id=o.player_id ORDER BY change DESC LIMIT 15;
-- search
SELECT name,season,count(*) games,sum(fg_points) fg_points FROM gold_player_game JOIN players USING(player_id) WHERE name ILIKE '%%'||%(q)s||'%%' GROUP BY player_id,name,season ORDER BY name,season LIMIT 30;
-- quality
SELECT season,check_name,failed,severity,CASE WHEN failed=0 THEN 'pass' ELSE severity END status FROM quality_results ORDER BY season,check_name;
-- pipeline
SELECT id,status,started_at::text,round(extract(epoch FROM finished_at-started_at),1) seconds,error FROM pipeline_runs ORDER BY id DESC LIMIT 20;
