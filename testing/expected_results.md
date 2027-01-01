# Expected results (gold answers)

Every reference SQL was run on the cleaned database (466,101 calls). `evaluate.py` compares the agent's result with these automatically.
Examples (q01–q30) are also in Chroma; hold-out questions (h01–h11) are not, so the agent never saw their SQL.
Only the first 5 rows of each answer are shown.

## Examples in Chroma

### q01 (BP1): Which 10 police precincts (scout car areas) have the slowest average response time for priority 1 emergencies?

Rows: 10

|   precinct_sca |   calls |   avg_response_min |
|---------------:|--------:|-------------------:|
|            412 |      59 |               21.4 |
|            411 |      58 |               21.2 |
|            405 |     221 |               20   |
|           1009 |     121 |               18.5 |
|            911 |     398 |               18.2 |

### q02 (BP1): What is the average intake, dispatch, travel and total response time for each priority level?

Rows: 5

|   priority_level |   calls |   avg_intake_min |   avg_dispatch_min |   avg_travel_min |   avg_total_response_min |
|-----------------:|--------:|-----------------:|-------------------:|-----------------:|-------------------------:|
|                1 |   36801 |              1.7 |                4.1 |              9.5 |                     15.2 |
|                2 |   48087 |              1.9 |               37   |             10.1 |                     49   |
|                3 |   52902 |              2   |               59.5 |             10.2 |                     71.7 |
|                4 |    2188 |              1   |               30.9 |              8.1 |                     40.1 |
|                5 |      98 |              0.3 |                2.7 |              3.8 |                      6.7 |

### q03 (BP1): How many priority 1 calls took longer than 30 minutes to get a response, by month?

Rows: 6

| month   |   slow_priority1_calls |
|:--------|-----------------------:|
| 2016-01 |                    325 |
| 2016-02 |                    265 |
| 2016-03 |                    394 |
| 2016-04 |                    354 |
| 2016-05 |                    516 |

### q04 (BP2): How many 911 calls are received in each hour of the day?

Rows: 24

|   call_hour |   calls |
|------------:|--------:|
|           0 |   18419 |
|           1 |   16386 |
|           2 |   14018 |
|           3 |   11872 |
|           4 |    9964 |

### q05 (BP2): Which day of the week has the most calls that were not initiated by officers?

Rows: 7

| day_of_week   |   calls |
|:--------------|--------:|
| Saturday      |   60047 |
| Sunday        |   56239 |
| Friday        |   56040 |
| Monday        |   55723 |
| Thursday      |   53474 |

### q06 (BP2): What are the 5 busiest date-hour slots in the dataset?

Rows: 5

| call_date   |   call_hour |   calls |
|:------------|------------:|--------:|
| 2016-05-19  |          16 |     258 |
| 2016-03-08  |          16 |     235 |
| 2016-03-03  |          21 |     229 |
| 2016-05-25  |          16 |     229 |
| 2016-01-01  |           0 |     227 |

### q07 (BP2): How does the number of assault calls change by hour of the day?

Rows: 24

|   call_hour |   assault_calls |
|------------:|----------------:|
|           0 |            1433 |
|           1 |            1209 |
|           2 |            1115 |
|           3 |             758 |
|           4 |             590 |

### q08 (BP3): Which call categories most often end with 'NO PROBLEM FOUND'?

Rows: 10

| category          |   calls_with_outcome |   no_problem_found |   pct_no_problem |
|:------------------|---------------------:|-------------------:|-----------------:|
| SA                |                22801 |              19106 |             83.8 |
| ANIMAL            |                 2248 |                837 |             37.2 |
| DISORDERLY PERSON |                18143 |               5733 |             31.6 |
| RAPE              |                  528 |                166 |             31.4 |
| ASSAULT           |                18172 |               4799 |             26.4 |

### q09 (BP3): What are the 10 most common call categories and what share of all calls does each have?

Rows: 10

| category           |   calls |   pct_of_all_calls |
|:-------------------|--------:|-------------------:|
| PRANK/OTHER        |  211565 |               45.4 |
| INVESTIGATE PERSON |   33694 |                7.2 |
| FAMILY TROUBLE     |   33496 |                7.2 |
| SA                 |   26083 |                5.6 |
| ASSAULT            |   21399 |                4.6 |

### q10 (BP3): How many calls ended in an arrest for each call category?

Rows: 10

| category           |   arrests |
|:-------------------|----------:|
| FAMILY TROUBLE     |      1412 |
| AR                 |       809 |
| SI                 |       487 |
| INVESTIGATE PERSON |       453 |
| ASSAULT            |       426 |

### q11 (BP4): Which 10 addresses generated the most 911 calls?

Rows: 10

| incident_address        |   calls |
|:------------------------|--------:|
| 11000 MANNING ST DET    |    2261 |
| 3000 E GRAND BLVD DET   |    1616 |
| 20700 GREENFIELD RD SOU |    1329 |
| 23200 W 8 MILE RD DET   |    1092 |
| 11000 MANNING S DET     |     960 |

### q12 (BP4): Which addresses had the most family trouble calls?

Rows: 10

| incident_address       |   family_trouble_calls |
|:-----------------------|-----------------------:|
| 22100 MOROSS RD DET    |                    112 |
| 2700 W GRAND BLVD DET  |                     81 |
| 5000 E OUTER DR DET    |                     50 |
| 6000 W OUTER DR DET    |                     47 |
| 11400 STOCKWELL ST DET |                     40 |

### q13 (BP5): Which 10 responding units handled the most calls and how long did they spend on scene on average?

Rows: 10

| unit_code   | primary_agency   |   calls_handled |   avg_time_on_scene_min |
|:------------|:-----------------|----------------:|------------------------:|
| 0201        | DPD              |            3815 |                    35.8 |
| 0210        | DPD              |            3426 |                    35.8 |
| WS6885      | WSPD             |            2911 |                    27.4 |
| 0301        | DPD              |            2856 |                    38.9 |
| 1101        | DPD              |            2824 |                    39   |

### q14 (BP5): How many calls did each agency handle and what share were officer-initiated?

Rows: 3

| agency   |   calls |   pct_officer_initiated |
|:---------|--------:|------------------------:|
| DPD      |  439862 |                    14.7 |
| WSPD     |   21131 |                    67   |
| HPP      |    5108 |                    11.4 |

### q15 (BP1): What is the average total response time for burglary calls in March 2016?

Rows: 1

|   calls |   avg_response_min |
|--------:|-------------------:|
|    1364 |               54.1 |

### q16 (BP3): How much time on scene did officers spend on calls where no problem was found?

Rows: 1

|   calls |   hours_on_scene |   avg_on_scene_min |
|--------:|-----------------:|-------------------:|
|   46720 |          12483.8 |                 16 |

### q17 (BP4): How many addresses called 911 at least 100 times?

Rows: 1

|   addresses |
|------------:|
|         501 |

### q18 (BP5): Which units made the most arrests?

Rows: 10

|   unit_code | primary_agency   |   arrests |
|------------:|:-----------------|----------:|
|        0610 | DPD              |        85 |
|        0604 | DPD              |        74 |
|        0201 | DPD              |        72 |
|        0905 | DPD              |        70 |
|        1102 | DPD              |        69 |

### q19 (BP6): How many violent calls (assault, robbery, rape, shootings) were there per month?

Rows: 6

| month   |   violent_calls |
|:--------|----------------:|
| 2016-01 |            3437 |
| 2016-02 |            2931 |
| 2016-03 |            4003 |
| 2016-04 |            3874 |
| 2016-05 |            4993 |

### q20 (BP6): Which precinct areas have the most shooting calls?

Rows: 10

|   precinct_sca |   shooting_calls |
|---------------:|-----------------:|
|            907 |              190 |
|            906 |              163 |
|            902 |              160 |
|           1206 |              158 |
|            903 |              154 |

### q21 (BP6): At what hours do shootings happen most often?

Rows: 24

|   call_hour |   shooting_calls |
|------------:|-----------------:|
|           0 |              643 |
|           1 |              528 |
|           2 |              467 |
|           3 |              321 |
|           4 |              259 |

### q22 (BP6): What is the average response time for robbery calls compared to assault calls?

Rows: 2

| category   |   calls |   avg_response_min |
|:-----------|--------:|-------------------:|
| ASSAULT    |   17268 |               32.4 |
| ROBBERY    |    1706 |               18.8 |

### q23 (BP7): How many family trouble calls were there each month?

Rows: 6

| month   |   family_trouble_calls |
|:--------|-----------------------:|
| 2016-01 |                   5242 |
| 2016-02 |                   4581 |
| 2016-03 |                   5645 |
| 2016-04 |                   5727 |
| 2016-05 |                   6335 |

### q24 (BP7): On which day of the week are family trouble calls most common?

Rows: 7

| day_of_week   |   family_trouble_calls |
|:--------------|-----------------------:|
| Sunday        |                   5705 |
| Saturday      |                   5305 |
| Monday        |                   4986 |
| Friday        |                   4576 |
| Tuesday       |                   4465 |

### q25 (BP7): How did family trouble calls end?

Rows: 10

| disposition                |   calls |   pct_calls |
|:---------------------------|--------:|------------:|
| INV - NO FURTHER ACTION    |    8015 |        25.9 |
| INV - FURTHER ACTION TAKEN |    7726 |        25   |
| REPORT                     |    5660 |        18.3 |
| NCF                        |    2414 |         7.8 |
| NO PROBLEM FOUND           |    2201 |         7.1 |

### q26 (BP7): How many addresses had 10 or more family trouble calls?

Rows: 1

|   addresses |
|------------:|
|         347 |

### q27 (BP8): How many car accidents were there each month?

Rows: 6

| month   |   accident_calls |
|:--------|-----------------:|
| 2016-01 |             2227 |
| 2016-02 |             2415 |
| 2016-03 |             2901 |
| 2016-04 |             2780 |
| 2016-05 |             3228 |

### q28 (BP8): At what hours do car accidents happen most?

Rows: 24

|   call_hour |   accident_calls |
|------------:|-----------------:|
|           0 |              567 |
|           1 |              513 |
|           2 |              515 |
|           3 |              379 |
|           4 |              282 |

### q29 (BP8): How many accidents had injuries?

Rows: 1

|   injury_accidents |
|-------------------:|
|               3235 |

### q30 (BP8): What share of traffic stops ended with a ticket?

Rows: 1

|   stops_with_outcome |   tickets |   pct_ticket |
|---------------------:|----------:|-------------:|
|                26225 |     15351 |         58.5 |

## Hold-out questions

### h01 (BP1): Which hour of the day has the slowest average response time for priority 1 calls?

Rows: 1

|   call_hour |   avg_response_min |
|------------:|-------------------:|
|          22 |               19.4 |

### h02 (BP1): Is the average response time for priority 2 calls longer on weekends than on weekdays?

Rows: 2

| day_type   |   avg_response_min |
|:-----------|-------------------:|
| weekday    |               45.8 |
| weekend    |               56.3 |

### h03 (BP2): What percentage of calls happen at night, between 22:00 and 05:59?

Rows: 1

|   pct_night_calls |
|------------------:|
|              25.8 |

### h04 (BP2): Which day in March 2016 had the most calls?

Rows: 1

| call_date   |   calls |
|:------------|--------:|
| 2016-03-03  |    3104 |

### h05 (BP3): How many calls ended with 'NO PROBLEM FOUND' in total?

Rows: 1

|   calls |
|--------:|
|   48190 |

### h06 (BP4): Which 5 addresses had the most priority 1 calls from citizens?

Rows: 5

| incident_address       |   priority1_calls |
|:-----------------------|------------------:|
| 3400 3RD ST DET        |               154 |
| 5000 E OUTER DR DET    |                44 |
| 5400 HOLCOMB ST DET    |                39 |
| 11400 STOCKWELL ST DET |                39 |
| 22100 MOROSS RD DET    |                37 |

### h07 (BP5): How many calls did Highland Park Police handle?

Rows: 1

|   calls |
|--------:|
|    5108 |

### h08 (BP6): Which month had the most assault calls?

Rows: 1

| month   |   assault_calls |
|:--------|----------------:|
| 2016-05 |            4477 |

### h09 (BP6): Сколько было грабежей (robbery) в марте 2016?

Rows: 1

|   calls |
|--------:|
|     341 |

### h10 (BP7): What is the average response time for family trouble calls?

Rows: 1

|   avg_response_min |
|-------------------:|
|               44.5 |

### h11 (BP8): How many accident calls happened on weekends?

Rows: 1

|   accident_calls |
|-----------------:|
|             5088 |
