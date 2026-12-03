"""
POST /api/phase/detect-columns
Reads the CSV header from S3, auto-detects column mappings, and samples rows
at random from the whole file to find combined date-and-time columns.
Body: {"jobId": "..."}
"""

import csv
import json
import os
import random

import boto3

from phase_calculator_core import auto_detect_columns, detect_datetime_columns

DATA_BUCKET = os.environ['DATA_BUCKET']
s3 = boto3.client('s3')

SAMPLE_ROWS = 20
SMALL_FILE_BYTES = 2 * 1024 * 1024  # read whole file below this
WINDOW_BYTES = 64 * 1024


def _parse_line(line):
    return next(csv.reader([line]), [])


def _sample_rows(key, size, header_len):
    """Up to SAMPLE_ROWS data rows drawn at random from the whole file."""
    if size <= SMALL_FILE_BYTES:
        text = s3.get_object(Bucket=DATA_BUCKET, Key=key)['Body'].read().decode('utf-8-sig', errors='replace')
        rows = [r for r in csv.reader(text.splitlines()[1:]) if len(r) == header_len]
        return random.sample(rows, min(SAMPLE_ROWS, len(rows)))

    rows = []
    for _ in range(SAMPLE_ROWS * 3):
        if len(rows) >= SAMPLE_ROWS:
            break
        offset = random.randrange(WINDOW_BYTES, size)
        end = min(size - 1, offset + WINDOW_BYTES)
        chunk = s3.get_object(Bucket=DATA_BUCKET, Key=key, Range=f'bytes={offset}-{end}')['Body'].read()
        lines = chunk.decode('utf-8', errors='replace').split('\n')
        # lines[0] is a partial line; lines[1] is whole if a newline follows it
        if len(lines) < 3:
            continue
        row = _parse_line(lines[1].rstrip('\r'))
        if len(row) == header_len:  # skips lines broken by quoted newlines
            rows.append(row)
    return rows


def lambda_handler(event, context):
    ip = event.get('requestContext', {}).get('identity', {}).get('sourceIp', 'unknown')
    body = json.loads(event.get('body', '{}'))
    job_id = body.get('jobId')

    if not job_id:
        return {
            'statusCode': 400,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': 'jobId is required'})
        }

    s3_key = f"uploads/{job_id}/input.csv"

    try:
        size = s3.head_object(Bucket=DATA_BUCKET, Key=s3_key)['ContentLength']
        resp = s3.get_object(Bucket=DATA_BUCKET, Key=s3_key, Range=f'bytes=0-{WINDOW_BYTES - 1}')
        first_bytes = resp['Body'].read().decode('utf-8-sig', errors='replace')
        columns = [col.strip() for col in _parse_line(first_bytes.split('\n')[0].rstrip('\r'))]

        detected = auto_detect_columns(columns)

        rows = _sample_rows(s3_key, size, len(columns))
        combined = detect_datetime_columns(columns, rows)

        # Never preselect a combined column: files often hold several
        # (police arrival, report time...) and only the user knows which one
        # is the event time
        for field in ('date', 'time'):
            if detected[field] in combined:
                detected[field] = None

        print(f"[detect] ip={ip} jobId={job_id} columns={len(columns)} sampled={len(rows)} "
              f"combined={combined} detected={detected}")

        return {
            'statusCode': 200,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({
                'columns': columns,
                'detected': detected,
                'combinedColumns': combined
            })
        }
    except s3.exceptions.NoSuchKey:
        return {
            'statusCode': 404,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': 'CSV not found. Upload may not be complete.'})
        }
    except Exception as e:
        return {
            'statusCode': 500,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': str(e)})
        }
