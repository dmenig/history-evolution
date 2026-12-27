# What this is and why it is built this way

## The goal

Understand all of history from one picture. It is the counterpart of the music evolution graph: there, genres that gave rise to other genres; here, events that led to other events.

## The ideas it starts from

- **Events, not countries.** The first idea was one node per country. Events work better, because what matters is what happened to people, and most of it crosses borders.
- **"Event" is meant broadly.** Wars and treaties, but also epidemics, famines, inventions, laws, religions, ideas, migrations and economic shocks.
- **What counts is how many people were affected, and how much.** An event earns its place by the number of people it touched times how hard it hit each of them, not by how famous it is.
- **Links are causes.** The equivalent of "this genre influenced that one" is "this event led to that one".
- **The graph completes itself.** Start from a list, ask every event for its parents and children, add the new ones, and repeat until nothing new needs adding.
- **Every event can be explored.** Hovering or opening one shows what happened, its parents, its children, and the countries it touched, drawn with the borders of that time.
- **Built cheaply.** Haiku does the bulk of the work from the command line, on a Claude subscription.
- **Start small.** A first version covers 1890–1950 with about 150 events. If it helps, the full version aims for about 4,000.

## The choices made along the way

### Size is a share of humanity
Impact is people affected × intensity, divided by everyone alive at the time. In absolute numbers the 20th century would dwarf everything before it, simply because more people were alive.

### Only direct effects are counted
An invention can end up touching billions. Counting that would credit it with everything that followed, so each event is scored only on the people it changed directly and soon after. Its later influence shows in what it led to.

### History needs a cutoff
Genres run out; events do not, because there is always a smaller one. "Until nothing new" therefore means "until nothing new is big enough". A small event still gets in when it was a major cause of a big one, as with the assassination of Franz Ferdinand. That inherited importance fades with every step back, so the search ends.

### A part is not a consequence
A battle belongs to its war; the war did not cause it in the sense meant here. Parts are kept apart from causes. They get their own bubble only if they are big enough by themselves, and are otherwise listed inside the larger event. Military campaigns face a higher bar still, or the two world wars would fill the picture with their own pieces.

### A wrong link is worse than a missing one
A link is trusted when both events name each other. When only one does, it is questioned separately and dropped if historians would dispute it. Every link carries a sentence saying how the one led to the other.

Asked from memory, an event forgets some of its own causes. So once the list is known, each event is shown all the others and asked again.

### Wikipedia decides what is one event
The same event has many names. Each name is traced to its Wikipedia article, and one article is one event. Something with no article does not get in. Wikipedia also has separate articles for what is really one happening, such as a conference and the agreement it signed; those are merged.

### The starting list is a mix
No complete list of events exists. The start is Wikipedia's curated "vital articles", filtered down to real events, plus the biggest events asked for region by region. The second part is there because the first leans towards the West.

### Countries come back as a backdrop
Time runs left to right, and each world region has its own band, so the vertical position means something. Countries appear on the map, in their borders of the time.

### The cheap model does the bulk, a stronger one checks the top
Haiku finds, scores and links everything, and gives each score three times so that the middle one counts. Sonnet re-scores the biggest events, where a mistake would show most.

### Colour is lineage, icons are types
As in the music graph, colour depends on where an event comes from. Each event follows its strongest cause, that one follows its own, and so on back to a first event. Each of these families gets its own part of the colour wheel, and every branch its own shade, so related events look related. Events linked to nothing are grey.

The first version coloured events by type, with only three types. That said little about how history connects, and "change" covered too much. There are now ten types, each with its own icon: war, uprising, repression, rule and occupation, treaty and new state, law and reform, economy, famine and disease and disaster, invention, ideas and movements.

## What to keep in mind when reading it

- **The numbers are estimates by a language model,** steadied by fixed reference events and repeated asking. Read them as orders of magnitude, good for comparing, not for quoting.
- **The reference events are a judgement call.** Changing them moves everything else.
- **Small peoples weigh little.** Sizing by share of humanity favours China, India, Russia and the world wars. An atrocity that destroyed a small people can fall below the cutoff. That follows from the choice of measure and says nothing about how grave it was.
- **What builds up slowly is hard to see.** Colonial rule or the spread of schooling has no single date, so it shows less than a war does. Events that began before the period are left out even when they went on into it.
- **Causes are simplified.** Historians argue about most of these links; the graph shows the widely accepted ones.
- **A colour shows one line of descent.** Most events have several causes, and the colour follows only the strongest. The lines show the others.
- **Old borders are approximate.** Colonies are often grouped, some states are missing in some years, and peoples without a state do not appear.
- **Coverage follows what is written in English.** Asking region by region reduces that bias without removing it.
