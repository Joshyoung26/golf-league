# Golf League

Seven golfers, ten weeks. Each golfer creates a password and posts their own gross score. The card shows points and the scoring average.

The starting average is 10 scores from last year. Each golfer enters those after logging in, oldest in 1 and newest in 10. The highest and the lowest come out, and the middle 8 is the average.

Each score posted this year pushes the oldest score off. The average on the card is the middle 8 of the most recent 10. A week earns a point when the score is the same as the average carried into that week, or lower.

Each week a golfer plays a match against every other golfer who posted a score. The lower score wins one point. The same score splits that point, half each. A missed week is zero.

## Host it

The site is meant to run on Render, from this GitHub repo. `render.yaml` describes the service.

Render's free instance forgets files whenever it restarts, and the scores live in a file. The blueprint uses the smallest always-on instance and a 1 GB disk so the card stays. On Render's published prices that is $7 a month for the instance and $0.25 a month for the disk.

In the Render dashboard, choose **New**, then **Blueprint**, and pick this repo. Render reads `render.yaml`. The first time the service starts it creates an empty card. There is no email reset. Keep the disk.

## Run it on this computer

Double-click `start.bat`, or from this folder:

```
python app.py
```

The console prints a local address and a Wi-Fi address. Phones on the same Wi-Fi open the Wi-Fi address. Close the console window to stop it.

Scores and passwords stay in the `data` folder. Keep that folder if you want the card to remain next time.
