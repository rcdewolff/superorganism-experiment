# Single video experiment

Requires `./remote/Wildebeest_ The Great Migration & Survival _ African Wildlife Documentary.mp4` file. Download from YouTube url <https://www.youtube.com/watch?v=tX-TooRdaXk>.

Install dependencies, e.g. using pip and virtual environment:

```bash
py -m venv .venv
call .venv/Scripts/activate # Whichever method to activate virtual environment on your OS.
pip install -r requirements.txt # Requirements for superorganism
cd self_hosted_youtube
pip install -r requirements.txt # Additional requirements for this experiment
```

On Windows, need to set `HOME` variable, in powershell (maybe need to run as administrator), fully restart VSCode and open new terminal after (if using VSCode):

```powershell
setx HOME $env:USERPROFILE
```

Experiment requires existing sporestack token. If you possess token, store token locally using sporestack cli (name `primary` is default name).

```bash
sporestack token import primary --key YOUR_TOKEN_HERE
```

Setup desired server info in `./local/config.py`, server browsing can be done using `sporestack server COMMAND` (optionally provide `--provider PROVIDER` argument):

```bash
sporestack server flavors
sporestack server operating_systems
sporestack server regions
```

Launch server and deploy files on server:

```bash
python commands.py launch
python commands.py deploy
```

Run experiment. Either repeatedly watch video manually at `http://VPS_IP:80` or run experiments:

```bash
python stream.py http://VPS_IP:80/video --viewers 1 --repeats 5 --fast # 1 viewer, as fast as allowed by network
python stream.py http://VPS_IP:80/video --viewers 0 1 5 10 20 --repeats 5 # Multiple viewer test
```

Fetch .csv files from server:

```bash
python commands.py fetch
```

Delete the server once experimenting is done (this attempts to fetch files once more):

```bash
python commands.py delete
```

Sanity check to see active servers for locally stored token (`deleted_at` and `deleted_by` will show when it was deleted / when it will be deleted):

```bash
sporestack server list --token primary
```
