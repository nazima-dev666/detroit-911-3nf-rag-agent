# Expected results for agent testing

Gold answers: each reference SQL was run on the cleaned database (466,101 calls). `evaluate()` in notebook 02 compares the agent's result with these automatically (same numbers, ignoring column names and row order). q01–q15 are also in Chroma as examples; h01–h09 are **hold-out** questions the agent has never seen (h07 needs WITH, h08 is in Russian, h09 is the question that used to return an empty result because of priority = 1).

## Examples in Chroma

### q01 (BP1): Which 10 police precincts (scout car areas) have the slowest average response time for priority 1 emergencies?

Rows: 10, query time 1.83 s.

|   precinct_sca |   calls |   avg_response_min |
|---------------:|--------:|-------------------:|
|            412 |      59 |               21.4 |
|            411 |      58 |               21.2 |
|            405 |     221 |               20   |
|           1009 |     121 |               18.5 |
|            911 |     398 |               18.2 |
|            801 |     380 |               18.1 |

### q02 (BP1): What is the average intake, dispatch, travel and total response time for each priority level?

Rows: 5, query time 0.45 s.

|   priority_level |   calls |   avg_intake_min |   avg_dispatch_min |   avg_travel_min |   avg_total_response_min |
|-----------------:|--------:|-----------------:|-------------------:|-----------------:|-------------------------:|
|                1 |   36801 |              1.7 |                4.1 |              9.5 |                     15.2 |
|                2 |   48087 |              1.9 |               37   |             10.1 |                     49   |
|                3 |   52902 |              2   |               59.5 |             10.2 |                     71.7 |
|                4 |    2188 |              1   |               30.9 |              8.1 |                     40.1 |
|                5 |      98 |              0.3 |                2.7 |              3.8 |                      6.7 |

### q03 (BP1): How many priority 1 calls took longer than 30 minutes to get a response, by month?

Rows: 6, query time 0.30 s.

| month   |   slow_priority1_calls |
|:--------|-----------------------:|
| 2016-01 |                    325 |
| 2016-02 |                    265 |
| 2016-03 |                    394 |
| 2016-04 |                    354 |
| 2016-05 |                    516 |
| 2016-06 |                    606 |

### q04 (BP2): How many 911 calls are received in each hour of the day?

Rows: 24, query time 0.22 s.

|   call_hour |   calls |
|------------:|--------:|
|           0 |   18419 |
|           1 |   16386 |
|           2 |   14018 |
|           3 |   11872 |
|           4 |    9964 |
|           5 |    8628 |

### q05 (BP2): Which day of the week has the most calls that were not initiated by officers?

Rows: 7, query time 0.73 s.

| day_of_week   |   calls |
|:--------------|--------:|
| Saturday      |   60047 |
| Sunday        |   56239 |
| Friday        |   56040 |
| Monday        |   55723 |
| Thursday      |   53474 |
| Tuesday       |   52707 |

### q06 (BP2): What are the 5 busiest date-hour slots in the dataset?

Rows: 5, query time 0.13 s.

| call_date   |   call_hour |   calls |
|:------------|------------:|--------:|
| 2016-05-19  |          16 |     258 |
| 2016-03-08  |          16 |     235 |
| 2016-03-03  |          21 |     229 |
| 2016-05-25  |          16 |     229 |
| 2016-01-01  |           0 |     227 |

### q07 (BP2): How does the number of assault calls change by hour of the day?

Rows: 24, query time 0.07 s.

|   call_hour |   assault_calls |
|------------:|----------------:|
|           0 |            1433 |
|           1 |            1209 |
|           2 |            1115 |
|           3 |             758 |
|           4 |             590 |
|           5 |             379 |

### q08 (BP3): Which call categories most often end with 'NO PROBLEM FOUND'?

Rows: 10, query time 1.44 s.

| category          |   calls_with_outcome |   no_problem_found |   pct_no_problem |
|:------------------|---------------------:|-------------------:|-----------------:|
| SA                |                22801 |              19106 |             83.8 |
| ANIMAL            |                 2248 |                837 |             37.2 |
| DISORDERLY PERSON |                18143 |               5733 |             31.6 |
| RAPE              |                  528 |                166 |             31.4 |
| ASSAULT           |                18172 |               4799 |             26.4 |
| DRUGS             |                 2939 |                769 |             26.2 |

### q09 (BP3): What are the 10 most common call categories and what share of all calls does each have?

Rows: 10, query time 0.37 s.

| category           |   calls |   pct_of_all_calls |
|:-------------------|--------:|-------------------:|
| PRANK/OTHER        |  211565 |               45.4 |
| INVESTIGATE PERSON |   33694 |                7.2 |
| FAMILY TROUBLE     |   33496 |                7.2 |
| SA                 |   26083 |                5.6 |
| ASSAULT            |   21399 |                4.6 |
| DISORDERLY PERSON  |   19044 |                4.1 |

### q10 (BP3): How many calls ended in an arrest for each call category?

Rows: 10, query time 0.04 s.

| category           |   arrests |
|:-------------------|----------:|
| FAMILY TROUBLE     |      1412 |
| AR                 |       809 |
| SI                 |       487 |
| INVESTIGATE PERSON |       453 |
| ASSAULT            |       426 |
| TS                 |       348 |

### q11 (BP4): Which 10 addresses generated the most 911 calls?

Rows: 10, query time 4.06 s.

| incident_address        |   calls |
|:------------------------|--------:|
| 11000 MANNING ST DET    |    2261 |
| 3000 E GRAND BLVD DET   |    1616 |
| 20700 GREENFIELD RD SOU |    1329 |
| 23200 W 8 MILE RD DET   |    1092 |
| 11000 MANNING S DET     |     960 |
| 6000 MCMILLAN ST DET    |     936 |

### q12 (BP4): Which addresses had the most family trouble calls?

Rows: 10, query time 0.25 s.

| incident_address       |   family_trouble_calls |
|:-----------------------|-----------------------:|
| 22100 MOROSS RD DET    |                    112 |
| 2700 W GRAND BLVD DET  |                     81 |
| 5000 E OUTER DR DET    |                     50 |
| 6000 W OUTER DR DET    |                     47 |
| 11400 STOCKWELL ST DET |                     40 |
| 600 PINGREE ST DET     |                     38 |

### q13 (BP5): Which 10 responding units handled the most calls and how long did they spend on scene on average?

Rows: 10, query time 2.10 s.

| unit_code   | primary_agency   |   calls_handled |   avg_time_on_scene_min |
|:------------|:-----------------|----------------:|------------------------:|
| 0201        | DPD              |            3815 |                    35.2 |
| 0210        | DPD              |            3426 |                    35.1 |
| WS6885      | WSPD             |            2911 |                    24.1 |
| 0301        | DPD              |            2856 |                    37.7 |
| 1101        | DPD              |            2824 |                    38.3 |
| 0610        | DPD              |            2823 |                    38.8 |

### q14 (BP5): How many calls did each agency handle and what share were officer-initiated?

Rows: 3, query time 1.14 s.

| agency   |   calls |   pct_officer_initiated |
|:---------|--------:|------------------------:|
| DPD      |  439862 |                    14.7 |
| WSPD     |   21131 |                    67   |
| HPP      |    5108 |                    11.4 |

### q15 (BP1): What is the average total response time for burglary calls in March 2016?

Rows: 1, query time 0.14 s.

|   calls |   avg_response_min |
|--------:|-------------------:|
|    1364 |               54.1 |

## Hold-out questions

### h01: How many robbery calls were there in April 2016?

Rows: 1, query time 0.02 s.

|   robbery_calls |
|----------------:|
|             331 |

### h02: What percentage of calls happen at night, between 22:00 and 05:59?

Rows: 1, query time 0.15 s.

|   pct_night_calls |
|------------------:|
|              25.8 |

### h03: Which precinct area had the most burglary calls?

Rows: 1, query time 0.15 s.

|   precinct_sca |   burglary_calls |
|---------------:|-----------------:|
|            907 |              273 |

### h04: Is the average response time for priority 2 calls longer on weekends than on weekdays?

Rows: 2, query time 0.38 s.

| day_type   |   calls |   avg_response_min |
|:-----------|--------:|-------------------:|
| weekday    |   33487 |               45.8 |
| weekend    |   14600 |               56.3 |

### h05: How many calls ended with a ticket issued for traffic stops?

Rows: 1, query time 0.15 s.

|   tickets |
|----------:|
|     15351 |

### h06: Show the 5 units with the longest average travel time, counting only units with at least 200 dispatched calls.

Rows: 5, query time 1.37 s.

|   unit_code |   calls |   avg_travel_min |
|------------:|--------:|-----------------:|
|        0801 |     209 |             14.6 |
|        0609 |     619 |             14.6 |
|        0502 |     658 |             13.5 |
|        0614 |     326 |             13.3 |
|        1210 |    1180 |             13.3 |

### h07: Show the top 5 responding units and the most common disposition for calls they handled.

Rows: 5, query time 0.17 s.

| unit_code   |   handled_calls | most_common_disposition    |   disposition_calls |
|:------------|----------------:|:---------------------------|--------------------:|
| 0201        |            3815 | NO PROBLEM FOUND           |                 858 |
| 0210        |            3426 | INV - FURTHER ACTION TAKEN |                 782 |
| WS6885      |            2911 | DETAIL COMPLETED           |                 744 |
| 0301        |            2856 | INV - FURTHER ACTION TAKEN |                 751 |
| 1101        |            2824 | NO PROBLEM FOUND           |                 845 |

### h08: Сколько звонков приоритета 1 было в каждом месяце?

Rows: 6, query time 0.28 s.

| month   |   priority1_calls |
|:--------|------------------:|
| 2016-01 |              6238 |
| 2016-02 |              5613 |
| 2016-03 |              7191 |
| 2016-04 |              6999 |
| 2016-05 |              8313 |
| 2016-06 |              8088 |

### h09: Which 5 addresses had the most priority 1 calls from citizens?

Rows: 5, query time 2.09 s.

| incident_address       |   priority1_calls |
|:-----------------------|------------------:|
| 3400 3RD ST DET        |               154 |
| 5000 E OUTER DR DET    |                44 |
| 11400 STOCKWELL ST DET |                39 |
| 5400 HOLCOMB ST DET    |                39 |
| 22100 MOROSS RD DET    |                37 |
