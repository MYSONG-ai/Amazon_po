"""Download Italy sales for a Monday–Sunday interval and Sunday inventory.

Produces raw JSON for the Excel export; does not send messages or write Sheets.
"""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vendor_cli import SpApiClient, require_sp_env, marketplace_config, request_report, download_report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    args = parser.parse_args()
    start = datetime.strptime(args.start, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    end = datetime.strptime(args.end, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    if start.weekday() != 0 or end - start != timedelta(days=6):
        raise ValueError('Expected Monday through Sunday')
    os.environ['SP_MARKETPLACE'] = 'IT'
    client = SpApiClient(require_sp_env(), marketplace_config())
    result = {'account': 'Amazon IT (configured IT authorization)', 'start': args.start,
              'end': args.end, 'view': 'MANUFACTURING', 'reports': {}}
    pending = {}
    import time
    for kind, report_type, first in [('sales', 'GET_VENDOR_SALES_REPORT', start),
                                     ('inventory', 'GET_VENDOR_INVENTORY_REPORT', end)]:
        try:
            report_id = request_report(client, report_type, first,
                                       end.replace(hour=23, minute=59, second=59),
                                       {'reportPeriod': 'DAY', 'distributorView': 'MANUFACTURING',
                                        'sellingProgram': 'RETAIL'})
            result['reports'][kind] = {'report_id': report_id, 'status': 'REQUESTED'}
            pending[kind] = report_id
        except (Exception, SystemExit) as exc:
            result['reports'][kind] = {'status': 'ERROR', 'error': str(exc)}
    for _ in range(80):
        if not pending:
            break
        time.sleep(15)
        for kind, report_id in list(pending.items()):
            status = client.request('GET', f'/reports/2021-06-30/reports/{report_id}')
            state = status.get('processingStatus', '')
            print(kind, state, flush=True)
            result['reports'][kind]['status'] = state
            if state == 'DONE':
                result['reports'][kind]['payload'] = download_report(client, status['reportDocumentId'])
                del pending[kind]
            elif state in ('FATAL', 'CANCELLED'):
                del pending[kind]
    Path('weekly_export').mkdir(exist_ok=True)
    Path('weekly_export/italy_weekly.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if any(r['status'] != 'DONE' for r in result['reports'].values()):
        raise SystemExit('Some reports are unavailable; see JSON status')


if __name__ == '__main__':
    main()
