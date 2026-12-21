"""Starts a training job (build_job.py's folder) on Hugging Face Jobs, the way bass-v1 ran: the job folder
goes to the bucket Emanorick93/jobs-artifacts (mounted read-only at /job), outputs to the bucket
Emanorick93/lightscore-stimme under NAME (mounted at /out; train.sh resumes from what is there).

  python launch_job.py JOB_DIR NAME                 # shows what would happen, changes nothing
  python launch_job.py JOB_DIR NAME --upload        # copies the job folder to the bucket (no cost)
  python launch_job.py JOB_DIR NAME --upload --go   # also starts the job: this costs money

GPU time is billed per hour (a10g-large: bass-v1 took 16.8 h, about $28). Start only on the owner's word.
"""
import argparse, os
from huggingface_hub import HfApi, Volume

JOBS = 'Emanorick93/jobs-artifacts'
OUTS = 'Emanorick93/lightscore-stimme'
IMAGE = 'pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job')
    ap.add_argument('name', help='output folder in the bucket, e.g. voices-v1')
    ap.add_argument('--flavor', default='a10g-large')
    ap.add_argument('--timeout', default='30h')
    ap.add_argument('--upload', action='store_true')
    ap.add_argument('--go', action='store_true')
    a = ap.parse_args()
    api = HfApi()
    path = f'job-{a.name}'
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(a.job) for f in fs)
    print(f'job folder {a.job} ({size / 1e6:.0f} MB) -> hf://buckets/{JOBS}/{path}')
    print(f'outputs -> hf://buckets/{OUTS}/{a.name}; {a.flavor}, timeout {a.timeout}, image {IMAGE}')
    if a.upload:
        api.sync_bucket(a.job, f'hf://buckets/{JOBS}/{path}', quiet=True)
        print('uploaded')
    if not a.go:
        print('not started (add --go to start; it costs GPU time)')
        return
    job = api.run_job(
        image=IMAGE,
        command=['bash', '-c', 'apt-get update -qq && apt-get install -y -qq git build-essential >/dev/null && bash /job/train.sh'],
        env={'OUT': f'/out/{a.name}'},
        flavor=a.flavor,
        timeout=a.timeout,
        labels={'name': f'stimme-{a.name}'},
        volumes=[Volume(type='bucket', source=JOBS, mount_path='/job', read_only=True, path=path),
                 Volume(type='bucket', source=OUTS, mount_path='/out', read_only=False)],
    )
    print('started', job.id, job.url)


if __name__ == '__main__':
    main()
