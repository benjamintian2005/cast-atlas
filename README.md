# Cast Atlas

Maps of who shares scenes with whom in a TV show. Close together = often in scenes together. Colour = group.

## Use it

    python3 serve.py            # then open http://localhost:8765

Home is four seas (comedy, drama, animation, anime) where every show is an island. Open one for its map, click a person for their orbit, click land for a group.
Zooming far in or out, Escape and the Back button move between those levels. `/` jumps to the search box.

Search any show. If there is no map yet, press "Build a map" (only with serve.py running). From the command line:

    python3 pipeline/build.py "Seinfeld"                           # one show
    python3 pipeline/library.py                                    # every show in pipeline/shows.json that has no map yet
    python3 pipeline/library.py --again --only "Lost" "House"      # draw these again
    python3 pipeline/check.py                                      # checks every map, also against the pairs fans expect (known.json)

`shows.json` is the library. Most shows need no hints. The ones that do list a TVmaze id, a Wikipedia article, extra character pages,
names that are one person (`same`) or a word that always means one person (`words`).

`library.py` reads Wikipedia for all shows together, then draws. It holds a map back if fewer than 60% of episodes have a plot, fewer than
8 characters are found, or one group swallows more than 70% of the cast. It also names leads that are missing or suspiciously small.

Needs Python 3 with requests, numpy, scipy, scikit-learn, networkx and Pillow. No keys or accounts.

## How it works

1. TVmaze lists the episodes and credits. When shows share a name, the one with most episodes wins.
2. Wikipedia has a plot for nearly every episode. Character names come from its character pages, the credits and, for anime, AniList.
3. Two people named in the same sentence get points, the next sentence a bit less. A credited guest is tied to the people that plot is about.
   Points are divided by how much each is around overall, and ties that only span a few episodes count for less.
4. Groups come from Louvain clustering, nudged by which heading people are listed under (a family, a crew).
   Labels about identity (religion, ethnicity, orientation, health) are never used.
5. Several map placements are tried per show; the one that best keeps close people close is used.
6. Friends and Game of Thrones use real scene records instead, which also test the plot method.

Wikipedia allows an anonymous tool 10 requests a minute, so a new show takes one to a few minutes. Everything is cached.

`site/` is a plain static site. `geo.js` turns a show's points into land and finds room for names, `app.js` does the rest.
`data/` holds per show a .json, a face sheet (.webp) and the five leads (.s.webp); `index.json` feeds the home map and search, `leads.webp` holds the small faces on the islands.

## Known limits

- Plots name leads more than background characters, so small parts are less certain.
- "Episode plots" counts how often someone is named or credited, which is fewer than the episodes they appear in.
- Characters without a picture show initials. Live-action gaps use the actor's photo.

## Credits

Plots: Wikipedia, CC BY-SA 4.0; each map lists the pages it was built from. Episodes, credits, pictures: TVmaze, CC BY-SA.
Anime characters: AniList. Scenes: tidytuesday (Friends) and Jeffrey Lancaster (Game of Thrones).
Character art belongs to its owners.
