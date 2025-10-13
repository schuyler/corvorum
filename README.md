# Corvorum

It detects the presence of crows.

## Usage

Runs in Docker because BirdNET doesn't play well with native Python on MacOS.

```
docker build  -t corvorum:latest .
docker run --rm -v "$(pwd)/samples:/app/samples" corvorum:latest samples/crows/*
```

On Linux you can just `pip install -r requirements.txt` and run `detector.py` directly.
