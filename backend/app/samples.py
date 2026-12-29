"""Reproducible, clearly synthetic sample datasets. No personal data."""
import numpy as np
import pandas as pd

SAMPLES = [
    {"id":"bakery", "name":"A bakery's next order", "description":"Estimate how long a new order will take from past order records.", "goal":"How long will an order take?", "task":"regression", "target":"completion_hours", "theme":"peach"},
    {"id":"subscription", "name":"Keep customers coming back", "description":"Explore patterns in subscription behavior and predict renewal.", "goal":"Is a customer likely to renew?", "task":"classification", "target":"renewed", "theme":"green"},
    {"id":"event", "name":"Plan your next get-together", "description":"Estimate turnout for an event using fictional invitation and attendance records.", "goal":"How many guests might attend?", "task":"regression", "target":"attendee_count", "theme":"sky"},
    {"id":"survey", "name":"Make sense of a survey", "description":"Understand fictional feedback and uncover relationships between responses.", "goal":"What do our respondents value?", "task":"explore", "target":None, "theme":"lilac"},
]


def sample_frame(key: str):
    rng = np.random.default_rng(42)
    n = 240
    if key == "bakery":
        items = rng.integers(1, 65, n)
        workers = rng.integers(1, 5, n)
        complexity = rng.choice(["simple", "standard", "custom"], n)
        rush = rng.choice(["yes", "no"], n)
        extra = np.select([complexity=="custom", complexity=="standard"], [1.8, .7], default=0)
        hours = np.maximum(.25, (items*.24 + extra + 1.5)/workers + rng.normal(0,.45,n) + (rush=="yes")*.3)
        return pd.DataFrame({"items":items,"workers":workers,"complexity":complexity,"rush_order":rush,"completion_hours":hours.round(1)})
    if key == "subscription":
        months = rng.integers(1,36,n)
        visits = rng.integers(0,20,n)
        support = rng.integers(0,6,n)
        plan = rng.choice(["basic", "plus"], n)
        logits = -.8 + .055*months + .12*visits - .5*support + .3*(plan=="plus")
        renew = rng.random(n) < 1/(1+np.exp(-logits))
        return pd.DataFrame({"months_subscribed":months,"monthly_visits":visits,"support_requests":support,"plan":plan,"renewed":np.where(renew,"yes","no")})
    if key == "event":
        invited=rng.integers(12,160,n)
        event=rng.choice(["meetup","celebration","workshop"],n)
        weekday=rng.choice(["weekday","weekend"],n)
        lead=rng.integers(1,29,n)
        rate=np.clip(.36+.12*(event=="celebration")+.10*(weekday=="weekend")+.008*lead,.1,.9)
        attendance=rng.binomial(invited,rate)
        return pd.DataFrame({"invited_count":invited,"event_type":event,"weekday":weekday,"lead_time_days":lead,"attendee_count":attendance})
    if key == "survey":
        department = rng.choice(["design","engineering","business","other"],n)
        ease = rng.integers(1,6,n)
        quality = rng.integers(1,6,n)
        rating = np.clip(np.round((ease+quality)/2+rng.normal(0,.6,n)),1,5).astype(int)
        return pd.DataFrame({"field":department, "ease_of_use":ease,"quality":quality,"overall_rating":rating,"would_recommend":np.where(rating >=4,"yes","no")})
    raise KeyError(key)
