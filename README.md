# Golf League

Any number of golfers, 25 weeks. Each golfer creates a password and posts a new score for the week. The first account is the admin and does not play. The admin enters each golfer's 10 scores from last year and can correct a week. A score already on the card stays until the admin changes it. The card shows points and the scoring average. The admin is not on the card.

The starting average is 10 scores from last year, oldest in 1 and newest in 10. The highest and the lowest come out, and the middle 8 is the average.

Each score posted this year pushes the oldest score off. The average at the top of the card stays the middle 8 of the 10 most recent scores, even when the season runs past week 10. A missed week does not take a place in those 10. On the card, green scores are the ones in that average. A line through a score means it is out.

Each week keeps its own average, shown under the score. That is the average carried into that week. A score entered late is judged on that week's average for each golfer, even when the average at the top of the card has changed. A week earns a point when the score is the same as that week's average, or lower.

Each week a golfer plays a match against every other golfer who posted a score. The lower score wins one point. The same score splits that point, half each. A missed week is zero.

## Host it

The site runs on Render's free plan. That plan sleeps after a quiet stretch and forgets its own files, so the card is stored in the private repo `Joshyoung26/golf-league-data`. The first open after a sleep can take a minute. The scores stay.

`render.yaml` is the blueprint. In Render, choose **New**, then **Blueprint**, and pick `Joshyoung26/golf-league`.

Render asks for `LEAGUE_GITHUB_TOKEN`. On GitHub, open Settings, Developer settings, Fine-grained tokens, and generate a token. Limit it to the `golf-league-data` repo, with Contents set to Read and write. Paste that token into Render. Do not put the token in this repo, and do not make `golf-league-data` public. It holds password hashes. There is no email reset.

## On a phone

Open Join code on the card. A phone camera reads that code and opens the page where a golfer creates a password. Choose Print this page and hang that sheet where the golfers can see it. A sheet printed from the public site works on any phone. A sheet printed from this computer works on this Wi-Fi while the computer is running.

Open the site in the phone's browser, then add it to the home screen. It opens full screen, like an app. The scores stay on the website. There is no store download.

On an iPhone, use Safari. Tap Share, then Add to Home Screen.

On an Android phone, use Chrome. Tap Add to home screen, or the button on the page when Chrome offers it.

## Run it on this computer

Double-click `start.bat`, or from this folder:

```
python app.py
```

The console prints a local address and a Wi-Fi address. Phones on the same Wi-Fi open the Wi-Fi address. Close the console window to stop it.

Scores and passwords stay in the `data` folder. Keep that folder if you want the card to remain next time.
