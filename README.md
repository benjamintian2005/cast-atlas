# Cast Atlas

**https://cast-atlas.vercel.app**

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

`shows.json` is the library. Most shows need no hints. The ones that do list a TVmaze id, a Wikipedia article, a title for AniList (`ani`), extra character pages,
names that are one person (`same`; listed under `""`, a name is nobody), a word that always means one person (`words`),
text to ignore because it is nobody (`skip`: Camp Jaha, or the actors in brackets), main characters that short plots name only
once (`keep`), or a kind that TVmaze gets wrong (`kind`).

Everyone is drawn as a face, however small their part. A picture comes from the first of these that has one:

1. the character, on TVmaze or AniList, or on a sister show named in `kin` (Family Guy looks in The Cleveland Show)
2. `pics` in `shows.json`: another spelling (`"Klein": "Ryoutarou Tsuboi"`), a real person who appears as themselves (`{"real": "Oscar Wilde"}`),
   or a cut from an episode still (`{"still": [season, episode, left, top, width]}`, in % of its width)
3. the actor, on TVmaze or as a free photo from Wikipedia. When the credits skip a part, the character's Wikipedia page says who played it. Free photos are named with author and licence under the map and on the credits page

On a whole figure drawn on white, `pictures.py` looks for the head. Where it gets that wrong, `crop` says which square to take, or 0 for the usual one.

`library.py` reads Wikipedia for all shows together, then draws. It holds a map back if fewer than 60% of episodes have a plot, fewer than
8 characters are found, or one group swallows more than 70% of the cast. It also names leads that are missing or suspiciously small.

Needs Python 3 with requests, numpy, scipy, scikit-learn, networkx and Pillow. No keys or accounts.

## The public site

`site/` is one page for everything and works anywhere, with addresses like `#friends--rachel-green`. What makes link previews never runs the map, so

    python3 pipeline/share.py --address https://example.com        # makes dist/, about half a minute
    python3 serve.py dist                                          # look at it on http://localhost:8766

gives every show and character an address (`/friends`, `/friends/rachel-green`) with its own title, text and preview picture. The pictures are drawn by
the site's own map code (`card.js`) in Chrome without a window: one for the home map, one per show and one for each show's first three leads. Only what changed
is drawn again. `dist/` is plain files for a host that serves `friends.html` as `/friends` and `404.html` for the rest; `vercel.json` asks Vercel for that.

Old `#` links keep working on the public site. To put a new version online:

    python3 pipeline/share.py --address https://cast-atlas.vercel.app --unlisted
    vercel deploy dist --prod --yes --project cast-atlas --archive=tgz

`--unlisted` asks search engines to leave the site out; link previews still work. Leave it off to be found.

## When someone wants a picture gone

    python3 pipeline/faces.py off "Friends" "Ross Geller"          # one person
    python3 pipeline/faces.py off "Friends"                        # everyone in the show
    python3 pipeline/faces.py on "Friends"                         # pictures back

This takes the pictures out of the files, shows initials instead, and is noted in `shows.json` so no later build brings them back. Then run `share.py` and
put the site online again. The credits page (`site/credits.html`, made by `share.py` whenever the library changes) tells people how to ask.
Pictures that were already on GitHub stay in its history.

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
- About one character in twenty has no picture in these sources and shows initials: mostly one-off cartoon characters, and guests whose actor has no free photo.

## Credits

Plots: Wikipedia, CC BY-SA 4.0; each map lists the pages it was built from. Episodes, credits, pictures: TVmaze, CC BY-SA.
Anime characters: AniList. Scenes: tidytuesday (Friends) and Jeffrey Lancaster (Game of Thrones).
Character art belongs to its owners.
