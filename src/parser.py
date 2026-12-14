import json
import time
from datetime import date, timedelta
from pathlib import Path
from tqdm import tqdm
from garmin_personal_api import (
    GarminPersonalApiClient,
    PersonalApiAuthenticator,
    resolve_api_key,
)
from typing import Callable, Any
from dotenv import load_dotenv
import re
import pandas as pd

START_DATE = date(2024, 4, 3)
END_DATE = date.today()
CHUNK_SIZE = 28

DAILY_COLS = [
        'calendarDate', 'movement.steps.goal', 'movement.steps.value', 'movement.steps.distanceInMeters',
        'movement.floorsAscended.goal', 'movement.floorsAscended.value', 'movement.floorsAscended.distanceInMeters',
        'movement.floorsDescended.value', 'movement.floorsDescended.distanceInMeters', 'calories.burnedResting',
        'calories.burnedActive', 'calories.burnedTotal', 'heartRate.minValue', 'heartRate.maxValue',
        'heartRate.restingValue', 'intensityMinutes.goal', 'intensityMinutes.moderate', 'intensityMinutes.vigorous',
        'stress.avgLevel', 'stress.maxLevel', 'stress.restProportion', 'stress.activityProportion',
        'stress.uncategorizedProportion', 'stress.lowStressProportion', 'stress.mediumStressProportion',
        'stress.highStressProportion', 'stress.qualifier', 'stress.totalDurationInMillis',
        'stress.restDurationInMillis', 'stress.activityDurationInMillis', 'stress.uncategorizedDurationInMillis',
        'stress.lowStressDurationInMillis', 'stress.mediumStressDurationInMillis', 'stress.highStressDurationInMillis',
        'bodyBattery.minValue', 'bodyBattery.maxValue', 'bodyBattery.chargedValue', 'bodyBattery.drainedValue',
        'bodyBattery.latestValue', 'bodyBattery.featureVersion', 'respiration.avgValue', 'respiration.maxValue',
        'respiration.minValue', 'respiration.latestValue'
    ]
HRV_COLS = [
        'calendarDate', 'weeklyAvg', 'lastNightAvg', 'lastNight5MinHigh', 'status', 'feedbackPhrase', 'createTimeStamp',
        'baseline.lowUpper', 'baseline.balancedLow', 'baseline.balancedUpper', 'baseline.markerValue'
    ]
SLEEP_COLS = [
        'calendarDate', 'sleepTimeSeconds', 'napTimeSeconds', 'sleepWindowConfirmed', 'sleepWindowConfirmationType',
        'sleepStartTimestampLocal', 'sleepEndTimestampLocal', 'unmeasurableSleepSeconds', 'deepSleepSeconds',
        'lightSleepSeconds', 'remSleepSeconds', 'awakeSleepSeconds', 'averageRespirationValue',
        'lowestRespirationValue', 'highestRespirationValue', 'awakeCount', 'avgSleepStress',
        'sleepScoreFeedback', 'sleepScoreInsight', 'sleepScorePersonalizedInsight',
        'sleepScores.totalDuration.qualifierKey', 'sleepScores.totalDuration.optimalStart',
        'sleepScores.totalDuration.optimalEnd', 'sleepScores.stress.qualifierKey', 'sleepScores.stress.optimalStart',
        'sleepScores.stress.optimalEnd', 'sleepScores.awakeCount.qualifierKey', 'sleepScores.awakeCount.optimalStart',
        'sleepScores.awakeCount.optimalEnd', 'sleepScores.overall.value', 'sleepScores.overall.qualifierKey',
        'sleepScores.remPercentage.value', 'sleepScores.remPercentage.qualifierKey',
        'sleepScores.remPercentage.optimalStart', 'sleepScores.remPercentage.optimalEnd',
        'sleepScores.remPercentage.idealStartInSeconds', 'sleepScores.remPercentage.idealEndInSeconds',
        'sleepScores.restlessness.qualifierKey', 'sleepScores.restlessness.optimalStart',
        'sleepScores.restlessness.optimalEnd', 'sleepScores.lightPercentage.value',
        'sleepScores.lightPercentage.qualifierKey', 'sleepScores.lightPercentage.optimalStart',
        'sleepScores.lightPercentage.optimalEnd', 'sleepScores.lightPercentage.idealStartInSeconds',
        'sleepScores.lightPercentage.idealEndInSeconds', 'sleepScores.deepPercentage.value',
        'sleepScores.deepPercentage.qualifierKey', 'sleepScores.deepPercentage.optimalStart',
        'sleepScores.deepPercentage.optimalEnd', 'sleepScores.deepPercentage.idealStartInSeconds',
        'sleepScores.deepPercentage.idealEndInSeconds'
    ]
ACTI_COLS = [
        'activityId', 'activityName', 'startTimeLocal', 'distance', 'duration', 'elapsedDuration', 'movingDuration',
        'averageSpeed', 'calories', 'bmrCalories', 'averageHR', 'maxHR', 'steps', 'aerobicTrainingEffect',
        'anaerobicTrainingEffect', 'lapCount', 'totalSets', 'activeSets', 'totalReps', 'trainingEffectLabel',
        'activityTrainingLoad', 'moderateIntensityMinutes', 'vigorousIntensityMinutes', 'elevationCorrected',
        'manualActivity', 'activityType.typeKey', 'maxSpeed', 'averageRunningCadenceInStepsPerMinute',
        'maxRunningCadenceInStepsPerMinute', 'avgStrideLength', 'elevationGain', 'elevationLoss', 'minElevation',
        'maxElevation', 'hrTimeInZone_1', 'hrTimeInZone_2', 'hrTimeInZone_3', 'hrTimeInZone_4', 'hrTimeInZone_5'
    ]

def generate_date_ranges(
        start_date: date,
        end_date: date,
        chunk_size: int
) -> list[list[str]]:
    ranges = []
    current_start = start_date
    while current_start <= end_date:
        current_end = current_start + timedelta(days=chunk_size-1)
        current_end = min(current_end, end_date)
        ranges.append([current_start.isoformat(), current_end.isoformat()])
        current_start = current_end + timedelta(days=1)
    return ranges

def fetch_chunked_endpoint(
    fetch_fn: Callable[[str, str], Any],
    date_ranges: list[list[str]],
    filepath: Path | str | None = None,
    desc: str = "Downloading data"
) -> list[dict]:

    if filepath and Path(filepath).exists():
        with open(filepath, 'r', encoding='utf-8') as f:
            all_data = json.load(f)
    else:
        all_data = []

    existing_dates = {item.get('calendarDate') for item in all_data if item.get('calendarDate')}

    for start_str, end_str in tqdm(date_ranges, desc=desc):
        if start_str in existing_dates or end_str in existing_dates:
            continue

        response = None
        for attempt in range(3):
            try:
                response = fetch_fn(start_str, end_str)
                break
            except Exception as e:
                if '429' in str(e):
                    tqdm.write(
                        f"API limit exceeded for {start_str} - {end_str}."
                        f"\nTrying again in a few seconds... (Attempt {attempt+1}/3)"
                    )
                    time.sleep(30)
                elif re.search(r'\b5\d{2}\b', str(e)):
                    tqdm.write(
                        f"Server error for {start_str} - {end_str}."
                        f"\nTrying again in a few seconds..."
                    )
                    time.sleep(5)
                else:
                    tqdm.write(f"Unexpected error for {start_str} - {end_str}: {e}")
                    break

        if response:
            if isinstance(response, list):
                items = response
            elif isinstance(response, dict):
                items = response.get('data') or response.get('hrvSummaries') or [response]
            else:
                items = [response]

            for item in items:
                c_date = item.get('calendarDate')
                if c_date and c_date not in existing_dates:
                    all_data.append(item)
                    existing_dates.add(c_date)
                elif not c_date:
                    all_data.append(item)

        time.sleep(0.3)

    all_data.sort(key=lambda x: x.get("calendarDate", ""))
    return all_data

def fetch_activities(
        client: GarminPersonalApiClient,
        start_date: date,
        filepath: Path | str | None = None,
        limit: int = 100,
        desc: str = "Downloading activities"
) -> list[dict]:
    all_activities = []
    if filepath and Path(filepath).exists():
        with open(filepath, 'r', encoding='utf-8') as f:
            all_activities = json.load(f)
    existing_ids = {a.get('activityId') for a in all_activities if a.get('activityId')}

    start = 0
    stop_fetching = False

    with tqdm(desc=desc, unit=" act") as pbar:
        while not stop_fetching:
            batch = client.search_activities(
                start=start,
                limit=limit,
            )
            start += len(batch)
            new_added = 0

            if not batch:
                break

            for a in batch:
                act_date =a.get('startTimeLocal', '')[:10]
                act_id = a.get('activityId')

                if (act_date or act_date < start_date.isoformat()) and act_id in existing_ids:
                    stop_fetching = True
                    break

                all_activities.append(a)
                existing_ids.add(act_id)
                new_added += 1

            pbar.update(new_added)
            time.sleep(0.3)

    all_activities.sort(key=lambda x: x.get("startTimeLocal", ""))
    return all_activities

def save_to_json(
        data: Any,
        filepath: Path,
):
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)

    with open(filepath, mode='w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    print(f"Saving data to: {filepath}")

if __name__ == "__main__":
    load_dotenv()

    RAW_DIR =  Path(__file__).resolve().parents[1] / 'data' / 'raw'
    print(f'Path to save data: {RAW_DIR}')

    api_key = resolve_api_key()

    with PersonalApiAuthenticator() as auth:
        token = auth.obtain_token(api_key)
    print(f'Authorization done')

    ranges = generate_date_ranges(START_DATE, END_DATE, CHUNK_SIZE)

    with GarminPersonalApiClient(token.access_token) as client:
        daily_data = fetch_chunked_endpoint(
            fetch_fn=client.get_daily_summaries,
            date_ranges=ranges,
            filepath=RAW_DIR / 'daily.json',
            desc="Daily summaries"
        )
        save_to_json(daily_data, RAW_DIR / 'daily.json')

        daily_hrv = fetch_chunked_endpoint(
            fetch_fn=client.get_daily_hrv_summaries,
            date_ranges=ranges,
            filepath=RAW_DIR / 'daily_hrv.json',
            desc="Daily HRV"
        )
        save_to_json(daily_hrv, RAW_DIR / 'daily_hrv.json')

        daily_sleep = fetch_chunked_endpoint(
            fetch_fn=client.get_daily_sleep_summaries,
            date_ranges=ranges,
            filepath=RAW_DIR / 'daily_sleep.json',
            desc="Daily sleep"
        )
        save_to_json(daily_sleep, RAW_DIR / 'daily_sleep.json')

        activities_data = fetch_activities(
            client=client,
            start_date=START_DATE,
            filepath=RAW_DIR / 'activities.json',
            desc="Activities"
        )
        save_to_json(activities_data, RAW_DIR / 'activities.json')

def load_raw_dataframes(
    raw_dir: Path | str | None = None
)-> tuple[pd.DataFrame, pd.DataFrame]:
    if raw_dir is None:
        raw_dir = Path(__file__).resolve().parents[1] / "data" / "raw"
    else:
        raw_dir = Path(raw_dir)

    with open(raw_dir / 'daily.json', 'r', encoding='utf-8') as f:
        daily_raw = json.load(f)

    with open(raw_dir / 'daily_hrv.json', 'r', encoding='utf-8') as f:
        hrv_raw = json.load(f)

    with open(raw_dir / 'daily_sleep.json', 'r', encoding='utf-8') as f:
        sleep_raw = json.load(f)

    with open(raw_dir / 'activities.json', 'r', encoding='utf-8') as f:
        acti_raw = json.load(f)

    df_daily = pd.json_normalize(daily_raw)
    df_hrv = pd.json_normalize(hrv_raw)
    df_sleep = pd.json_normalize(sleep_raw)
    df_acti = pd.json_normalize(acti_raw)

    df_daily = df_daily[[c for c in DAILY_COLS if c in df_daily.columns]]
    df_hrv = df_hrv[[c for c in HRV_COLS if c in df_hrv.columns]]
    df_sleep = df_sleep[[c for c in SLEEP_COLS if c in df_sleep.columns]]
    df_acti = df_acti[[c for c in ACTI_COLS if c in df_acti.columns]]

    df_hrv = df_hrv.set_index('calendarDate').add_prefix('hrv_').reset_index()

    df_daily_merged = pd.merge(df_daily, df_sleep, on='calendarDate', how='left')
    df_daily_merged = pd.merge(df_daily_merged, df_hrv, on='calendarDate', how='left')

    return df_daily_merged, df_acti