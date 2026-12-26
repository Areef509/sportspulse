from pyspark.sql import SparkSession, Window, functions as F
s=SparkSession.builder.master("local[4]").config("spark.driver.memory","2g").getOrCreate()
I=lambda c:F.col(c).cast("int")
a=(s.read.csv("data/raw/shotdetail_2024.csv",header=True).dropDuplicates(["GAME_ID","GAME_EVENT_ID"])
   .select(F.lit(2025).alias("season"),I("PLAYER_ID").alias("player_id"),I("GAME_ID").alias("game_id"),F.to_date("GAME_DATE","yyyyMMdd").alias("game_date"),
           (F.substring("SHOT_TYPE",1,1).cast("int")*I("SHOT_MADE_FLAG")).alias("pts")))
b=(s.read.parquet("data/raw/pbp_regular_2026.parquet").where("is_field_goal=1")
   .select("season",F.split("player1_name"," ")[0].cast("int").alias("player_id"),I("game_id").alias("game_id"),"game_date",
           F.when(F.col("shot_result")=="Made",F.substring("action_type",1,1).cast("int")).otherwise(0).alias("pts")))
g=a.unionByName(b).groupBy("season","player_id","game_id","game_date").agg(F.sum("pts").alias("fg_points"))
w=Window.partitionBy("season","player_id").orderBy("game_date").rowsBetween(-4,0)
g.withColumn("rolling5",F.avg("fg_points").over(w)).write.mode("overwrite").partitionBy("season").parquet("data/gold/player_rolling_by_season")
for r in s.read.parquet("data/gold/player_rolling_by_season").groupBy("season").agg(F.count("*"),F.sum("fg_points")).orderBy("season").collect(): print("SPARK",r[0],"rows",r[1],"fg_points",r[2])
