"""Rebuild complete games on EMR, validating each game before publishing its possessions."""

import argparse
from collections import Counter
import json
import re
from uuid import uuid4

FT_ORDER = {10:(1,1), 11:(1,2), 12:(2,2), 13:(1,3), 14:(2,3), 15:(3,3)}

AUDIT_SCHEMA = "game_id string, season_id string, events int, periods int, technical_fta int, status string, possessions int"
FACT_SCHEMA = "game_id string, period_no int, start_event int, end_event int, offense_team_id long, start_seconds_remaining int, start_margin_offense int, start_type string, end_type string, offense_points int, duration_seconds int, fg2_attempts int, fg3_attempts int, offensive_ft_attempts int, turnovers int"
TECH_SCHEMA = "game_id string, period_no int, event_no int, team_id long, technical_points int"
GAP_SCHEMA = "game_id string, period_no int, start_event int, conflict_event int, end_event int, duration_seconds int, home_points int, away_points int, reason string"


class Review(ValueError):
    """This game's source events need review before inclusion in the sampling pool."""


def require(ok, reason):
    if not ok:
        raise Review(reason)


def team_id(value):
    return int(str(value).split(".")[0]) if value else None


def rebuild(game, rows):
    home, away = map(team_id, (game.team_id_home, game.team_id_away))
    gid = game.game_id
    source_order = sorted(rows, key=lambda r: (r.period, r.eventnum))
    ordered = []
    earliest = {}
    seen = {}
    for r in source_order:
        key = (r.period, r.eventnum)
        if key in seen:
            require(r == seen[key], "duplicate_event")
            continue
        seen[key] = r
        require(bool(re.fullmatch(r"\d{1,2}:[0-5]\d",r.pctimestring or "")), "clock_format")
        mm, ss = map(int,r.pctimestring.split(":"))
        tick = mm*60+ss
        if (r.eventmsgtype==4 and not team_id(r.player1_team_id)
              and tick>earliest.get(r.period,tick) and not r.score):
            continue
        earliest[r.period]=min(earliest.get(r.period,tick),tick)
        priority = -1 if r.eventmsgtype==12 else 1 if r.eventmsgtype==13 else 0
        ordered.append((r.period,-tick,priority,r.eventnum,r))
    ordered=[v[-1] for v in sorted(ordered,key=lambda v:v[:4])]
    periods = sorted({r.period for r in rows})
    require(periods == list(range(1, len(periods)+1)) and len(periods)>=4, "missing_period")
    stats = Counter()
    possessions, technical, gaps = [], [], []
    score = {home: 0, away: 0}
    for period in periods:
        if period > 4:
            require(score[home]==score[away], "overtime_started_without_tie")
        length = 720 if period<=4 else 300
        events = [r for r in ordered if r.period==period]
        opening_tip = (events[0].eventmsgtype==10 and period==1
                       and events[0].pctimestring=="12:00"
                       and not any(e.eventmsgtype==12 for e in events))
        require((events[0].eventmsgtype==12 or opening_tip) and events[-1].eventmsgtype==13, "period_markers")
        offense = None
        start = events[0].eventnum
        clock_start = length
        kind = "period_start"
        before = score.copy()
        tally = Counter()
        miss = None
        previous_clock = length
        next_ft = None
        gap = None
        for i,r in enumerate(events):
            typ,action = r.eventmsgtype,r.eventmsgactiontype
            require(bool(re.fullmatch(r"\d{1,2}:[0-5]\d",r.pctimestring or "")), "clock_format")
            minute,second = map(int,r.pctimestring.split(":"))
            clock = minute*60+second
            t = team_id(r.player1_team_id)
            if t not in (home,away) and typ in (1,2,3,5) and bool(r.homedescription)!=bool(r.visitordescription):
                t = home if r.homedescription else away
            desc = " ".join(v for v in (r.homedescription,r.visitordescription,r.neutraldescription) if v).upper()
            if typ==4 and t not in (home,away):
                if bool(r.homedescription)!=bool(r.visitordescription):
                    t = home if r.homedescription else away
                if clock>previous_clock and not r.score:
                    continue  # stale team-rebound record; a live player rebound can follow
            require(0<=clock<=previous_clock,"clock_order")
            previous_clock = clock
            old = score.copy()
            if r.score and r.score.strip():
                m=re.fullmatch(r"(\d+)\s*-\s*(\d+)",r.score.strip())
                require(m is not None,"score_format")
                score={away:int(m[1]), home:int(m[2])}
            is_tech = typ==3 and action==16 and "TECHNICAL" in desc
            scored=0
            if typ in (1,3):
                require(t in (home,away),"unknown_scorer")
                scored = (3 if "3PT" in desc else 2) if typ==1 else int("MISS" not in desc)
            require(all(score[x]-old[x]==(scored if x==t else 0) for x in (home,away)),"score_correction_or_missing")
            if is_tech:
                technical.append((gid,period,r.eventnum,t,scored))
                stats[t,"fta"]+=1
                continue
            special = typ==3 and ((action in (17,25,26) and "CLEAR PATH" in desc)
                                  or (action in (18,19) and "FLAGRANT" in desc))
            require(typ!=3 or special or (action in (10,11,12,13,14,15) and not any(s in desc for s in ("FLAGRANT","CLEAR PATH","AWAY FROM PLAY","TRANSITION TAKE","TECHNICAL"))),"special_free_throw")
            require(1<=typ<=13 or (typ==18 and not scored),"unhandled_event")
            if typ in (1,2,3,5):
                require(t in (home,away),"unknown_offense")
                if offense is None:
                    offense=t
            reason = None
            if special:
                reason = "special_free_throw"
            elif typ==10 and team_id(r.player3_team_id) not in (home,away):
                reason = "unknown_jump_winner"
            elif typ in (1,2,3,5) and offense!=t:
                reason = "conflicting_ball_control"
            elif typ==5 and next_ft is not None:
                reason = "turnover_during_free_throws"
            elif typ==3:
                num,total=FT_ORDER[action]
                if not ((num==1 and next_ft is None) or next_ft==(t,num,total,clock)):
                    reason = "free_throw_sequence"
            if reason and gap is None:
                gap = [start,clock_start,r.eventnum,Counter({offense:tally["points"]}),reason]
                if possessions and possessions[-1][1]==period and possessions[-1][3]==start:
                    prior=possessions.pop()
                    gap[0:2]=[prior[2],prior[5]]
                    gap[3][prior[4]]+=prior[9]
                miss=next_ft=None
            if gap is not None and typ in (1,2,3,5):
                offense=t
            other = away if offense==home else home
            end = None
            if typ in (1,2):
                stats[t,"fga"]+=1
                tally["fg3" if "3PT" in desc else "fg2"]+=1
                if typ==2:
                    miss=t
                else:
                    following=next((e for e in events[i+1:] if e.eventmsgtype in (1,2,3,5,10,13)
                                    and not (e.eventmsgtype==3 and e.eventmsgactiontype==16)),None)
                    plus_one=(following and following.eventmsgtype==3 and following.eventmsgactiontype==10
                              and team_id(following.player1_team_id)==t and following.pctimestring==r.pctimestring)
                    if not plus_one:
                        end="made_shot"
            elif special:
                stats[t,"fta"]+=1
                miss=next_ft=None
            elif typ==3:
                num,total=FT_ORDER[action]
                require(gap is not None or (num==1 and next_ft is None) or next_ft==(t,num,total,clock),"free_throw_sequence")
                next_ft=(t,num+1,total,clock) if num<total else None
                tally["fta"]+=1
                stats[t,"fta"]+=1
                miss=t if num==total and not scored else None
                if num==total and scored:
                    end="made_free_throw"
            elif typ==4 and miss is not None:
                require(t in (home,away),"unknown_rebound")
                if t!=miss:
                    end="defensive_rebound"
                miss=None
            elif typ==5:
                stats[t,"tov"]+=1
                tally["to"]+=1
                end="turnover"
            elif typ==10:
                winner=team_id(r.player3_team_id)
                if winner not in (home,away):
                    miss=None
                elif offense is None:
                    offense=winner
                elif offense!=winner:
                    # Some feeds also book the lost jump as a turnover at the same clock.
                    following=next((e for e in events[i+1:] if e.eventmsgtype not in (8,9)),None)
                    if not (following and following.eventmsgtype==5 and following.pctimestring==r.pctimestring
                            and team_id(following.player1_team_id)==offense):
                        end="jump_ball"
            elif typ==13:
                require(clock==0 and next_ft is None,"period_end")
                if clock_start>0 or sum(tally.values()):
                    end="period_end"
            tally["points"]+=scored
            if gap is not None:
                if scored:
                    gap[3][t]+=scored
                if typ in (1,10):
                    miss=None
                if end=="defensive_rebound" or (end=="turnover" and reason!="turnover_during_free_throws" and next_ft is None) or typ==13:
                    gaps.append((gid,period,gap[0],gap[2],r.eventnum,gap[1]-clock,
                                 gap[3][home],gap[3][away],gap[4]))
                    gap=None
                    offense=t if end=="defensive_rebound" else other
                    before=score.copy()
                    start,clock_start,kind=r.eventnum,clock,end
                    tally=Counter()
                    miss=next_ft=None
                continue
            if end:
                require(offense in (home,away) and next_ft is None,"unresolved_possession")
                possessions.append((gid,period,start,r.eventnum,offense,clock_start,before[offense]-before[other],
                                    kind,end,tally["points"],clock_start-clock,tally["fg2"],tally["fg3"],tally["fta"],tally["to"]))
                offense=other
                before=score.copy()
                start,clock_start,kind=r.eventnum,clock,end
                tally=Counter()
                miss=None
        require(sum(p[10] for p in possessions if p[1]==period)+sum(g[5] for g in gaps if g[1]==period)==length,"period_duration")
        for t in (home,away):
            skipped=sum(g[6 if t==home else 7] for g in gaps)
            require(sum(p[9] for p in possessions if p[4]==t)+sum(f[4] for f in technical if f[3]==t)+skipped==score[t],"period_score")
    for t,side in ((home,"home"),(away,"away")):
        require(score[t]==game["pts_"+side],"final_score")
        for stat in ("fga","fta","tov"):
            require(stats[t,stat]==game[stat+"_"+side],"box_"+stat)
    return possessions,technical,gaps


def evaluate(item):
    gid,(games,events)=item
    gs,rows=list(games),list(events)
    tech=sum(r.eventmsgtype==3 and r.eventmsgactiontype==16 for r in rows)
    periods=max((r.period for r in rows),default=0)
    try:
        require(len(gs)==1,"game_dimension_key")
        require(rows,"no_play_by_play")
        facts,ledger,gaps=rebuild(gs[0],rows)
        reason="partial" if gaps else "accepted"
    except Review as exc:
        facts,ledger,gaps,reason=[],[],[],str(exc)
    return (gid,gs[0].season_id if gs else "",len(rows),periods,tech,reason,len(facts)),facts,ledger,gaps


def main():
    from pyspark.sql import SparkSession, functions as F
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",required=True)
    ap.add_argument("--output",required=True)
    args=ap.parse_args()
    spark=SparkSession.builder.appName("NBA cross-season batch validation").getOrCreate()
    batch=uuid4().hex
    root=f"{args.output.rstrip('/')}/{batch}"
    try:
        tables={}
        for name in ("game","team","events"):
            path=f"hdfs:///user/hadoop/nba-batch/{batch}/{name}"
            spark.read.parquet(f"{args.input}/{name}.parquet").write.parquet(path)
            tables[name]=spark.read.parquet(path)
        games=tables["game"]
        work=games.rdd.keyBy(lambda r:r.game_id).cogroup(tables["events"].rdd.keyBy(lambda r:r.game_id),8).map(evaluate).cache()
        audit=spark.createDataFrame(work.map(lambda r:r[0]),AUDIT_SCHEMA)
        facts=spark.createDataFrame(work.flatMap(lambda r:r[1]),FACT_SCHEMA)
        ledger=spark.createDataFrame(work.flatMap(lambda r:r[2]),TECH_SCHEMA)
        dim_game=games.selectExpr("game_id","season_id","to_date(game_date) game_date","cast(split_part(cast(team_id_home as string),'.',1) as bigint) home_team_id","cast(split_part(cast(team_id_away as string),'.',1) as bigint) away_team_id","cast(pts_home as int) home_final","cast(pts_away as int) away_final")
        facts=facts.join(dim_game.select("game_id","home_team_id"),"game_id").withColumn("is_home_offense",F.col("offense_team_id")==F.col("home_team_id")).drop("home_team_id").withColumn("rule_version",F.lit("batch_v3"))
        gaps=spark.createDataFrame(work.flatMap(lambda r:r[3]),GAP_SCHEMA)
        for name,df in {"game_audit":audit,"excluded_segments":gaps,"fact_possession":facts,"fact_technical_ft":ledger,"dim_game":dim_game,
                        "dim_date":dim_game.select("game_date").distinct().selectExpr("game_date","year(game_date) calendar_year","month(game_date) calendar_month"),
                        "dim_team":tables["team"].selectExpr("cast(id as bigint) team_id","abbreviation","full_name")}.items():
            df.write.parquet(f"{root}/{name}")
        audit=spark.read.parquet(f"{root}/game_audit")
        summary=[r.asDict() for r in audit.groupBy("status").agg(F.count("*").alias("games"),F.sum("events").alias("events"),F.sum("possessions").alias("possessions")).collect()]
        saved=spark.read.parquet(f"{root}/fact_possession").count()
        assert saved==sum(r["possessions"] for r in summary)
        assert audit.count()==games.count()==audit.select("game_id").distinct().count()
        coverage=[r.asDict() for r in audit.groupBy((F.col("status")=="accepted").alias("accepted")).agg(F.sum((F.col("periods")>4).cast("int")).alias("overtime_games"),F.sum((F.col("technical_fta")>0).cast("int")).alias("technical_ft_games")).collect()]
        report=json.dumps(dict(output=root,status=summary,coverage=coverage),sort_keys=True)
        spark.range(1).select(F.lit(report).alias("value")).write.text(f"{root}/verified")
        print(report,flush=True)
    finally:
        spark.stop()


if __name__=="__main__":
    main()
