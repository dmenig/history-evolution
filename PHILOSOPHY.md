# What this is and why it is built this way

## The goal

Understand all of history from one picture. It is the counterpart of the music evolution graph: there, genres that gave rise to other genres; here, events that led to other events.

## The ideas it starts from

- **Events, not countries.** The first idea was one node per country. Events work better, because what matters is what happened to people, and most of it crosses borders.
- **"Event" is meant broadly.** Wars and treaties, but also epidemics, famines, inventions, laws, elections, religions, migrations and economic shocks. The birth of capitalism or liberalism counts too, and so does a book that shaped a regime, or a slow change in how people live, as long as most specialists agree that it happened.
- **What counts is how many people were affected, and how much.** An event earns its place by the number of people it touched times how hard it hit each of them, not by how famous it is.
- **Links are causes.** The equivalent of "this genre influenced that one" is "this event led to that one".
- **The graph completes itself.** Start from a list, ask every event for its parents and children, add the new ones, and repeat until nothing new needs adding.
- **Every event can be explored.** Hovering or opening one shows what happened, its parents, its children, and the countries it touched, drawn with the borders of that time.
- **Causes have weights.** The weight of a cause is how much less likely the event would have been without it.
- **History through one lens.** One type of event can be looked at alone, to follow wars, laws or inventions across the period. So can one region or one country, and the two combine: laws in India, wars in Africa.
- **Built on a subscription.** Claude does the work from the command line, within the limits of a normal subscription.
- **Start small, then all of it.** A first version covered 1890–1950 with about 150 events. This one goes from the first farmers to today, with about 6,000.

## The choices made along the way

### Size is a share of humanity
Impact is people affected × intensity, divided by everyone who lived during the event. In absolute numbers the 20th century would dwarf everything before it, simply because more people were alive.

Intensity asks how different people's lives would have been without the event. A fashion, a video format or a buzzword reaches billions and changes almost nothing for them, so it weighs almost nothing. Without this, selfies came out above the Reformation.

### Only direct effects are counted, for as long as they last
The people affected by an event are those whose life the event itself changed, however long it went on. A slave trade that lasted three centuries counts all three. An invention, a law or an idea with no end date counts its first hundred years. Such an event is compared with everyone who lived over those same years, since a century sees many more people than any one day. A change of regime or of law reaches everyone who lives under it, most of them lightly.

What came through another event is never included. The people caught in a war belong to the war, and none of them to the treaty or the shot that led to it. The transistor does not get the credit for every phone either: people met it inside the phone. The model scoring an event is told to leave its consequences out, because it would weigh them differently each time. If an event matters through what it led to, that is worked out from the links and their weights, by one rule that is the same for all: it is credited with a part of each later event, as large as what that event owes to it.

Broad ideas and systems need one more look. Asked about a turn in economic policy, the model counts everyone alive in the countries that took it, when most of them were reached by a sale, a law or a cut that is on the page too. So each broad idea, system or economic change is shown the events it led to, and is asked who is left. A system that ruled daily life by itself, like serfdom, keeps its size. The same change under two names is merged first.

The figures quoted for an idea or a system follow the same rule, whoever defends or attacks it. An early build gave communism the disputed death toll of the regimes that ruled in its name, and capitalism a count of wage workers. Now each is described by how people lived under it. The dead are counted in the famine, the war, the purge or the slave trade that killed them, and the links show where these came from.

The page shows both. Bubbles are sized by direct effects, and one button switches to direct effects plus consequences, where the assassination of Franz Ferdinand turns from a speck into one of the largest events there are.

### Ideas and slow changes count from when they took hold
Capitalism has no birthday and nobody declared the decline of community life, but both changed how people live and what happened next. They enter as events that start when most historians say they took shape. A period does not: the Victorian era is a label for a stretch of time and causes nothing, whereas something that happened during it can. The Enlightenment is in because it was a movement of ideas, carried by people and books. The rule of a dynasty or an empire is in too: people lived under it, as they lived under a colonial regime. Asked for "the biggest events", a model never names them, because it thinks of wars, so they are asked for apart: once for ideas, books and systems, and once for slow changes in how people live.

The question never names an answer. The scale of sizes does not either: it is fixed by made-up cases, so that no real event has a size we chose. An early version gave the decline of community life as an example of a slow change, and it duly came back as a discovery. Asked again without the example, the model did not name it. An example in the question only finds what we already thought of. What to ask instead is which well-known books argue that a society changed, field by field, and what change each is about.

A book is a lead and no proof. A slow change gets in only if most of the people who study it accept that it happened, whoever described it first. The thesis of one author, or a trend that serious researchers find no evidence for, stays out, however famous. By that rule the decline of American community life is out, because several researchers found that it changed form more than it declined. A book that set something off is different: it counts for what it caused, right or wrong.

By itself a book touches few lives. It earns its place through what it inspired, which again comes from the links.

### Influence across borders counts, and so does doubt about it
An election in one country can embolden people in another. Did the election of Donald Trump lift the far right elsewhere, or did the same wave carry them all? Both can be in the graph: the wave as a cause of each, and the example of one to the others, each with its own weight. Two events that only share a cause are not linked to each other. A link that historians debate stays with a low weight, and is dropped only if few would defend it.

### History needs a cutoff
Genres run out; events do not, because there is always a smaller one. "Until nothing new" therefore means "until nothing new is big enough". A small event still gets in when it was a major cause of a big one, as with the assassination of Franz Ferdinand. That inherited importance fades with every step back, so the search ends.

### A part is not a consequence
A battle belongs to its war; the war did not cause it in the sense meant here. Parts are kept apart from causes. They get their own bubble only if they are big enough by themselves, and are otherwise listed inside the larger event. Military campaigns face a higher bar still, or the two world wars would fill the picture with their own pieces. A battle that led to a lot, such as Stalingrad or the fall of Constantinople, gets its place that way. What set a war off is its cause, even when it was also its first act : the July Crisis, or the September 11 attacks.

There are three ways onto the page : the share of humanity an event affected, how much it led to, and how hard it struck. With the first alone, a book never gets in. Without the third, the genocide of a small people is missing. What an event led to is compared with other events of its time, because the wheel has had five thousand years to lead to things and the September 11 attacks twenty-five. Bubbles keep their true size whichever way they came in.

### A wrong link is worse than a missing one
A link is trusted when both events name each other. When only one does, it is questioned separately and dropped if few historians would defend it. Every link carries a sentence saying how the one led to the other.

Asked from memory, an event forgets some of its own causes. So once the list is known, each event is shown all the others and asked again.

### A cause weighs what its absence would have changed
"Major" or "minor" cause means something different to everyone. So each cause gets a question with an actual answer: had this one event never happened, everything before it staying the same, how likely was the consequence to happen anyway, at about the same time and scale? If the answer is 10%, the cause weighs 90%.

All the causes of one event are judged together, so they are compared with each other. Each weight stands alone between 0 and 1, and they are not shares of a total: an event that needed three causes at once gives all three a weight close to 1, and one that was coming anyway gives none much weight. That is why a famous spark can weigh less than a slow pressure behind it. A cause that hardly changed the odds is no cause, and is dropped.

The weights then drive everything else: how thick a line is, how much importance a cause inherits from what it set off, and the colours.

### Wikipedia decides what is one event
The same event has many names. Each name is traced to its Wikipedia article, and one article is one event. Something with no article does not get in. Wikipedia also has separate articles for what is really one happening, such as a conference and the agreement it signed, or electrification, the electrical grid and mains electricity; those are merged, and the entry kept is the whole one, with the name a history teacher would use. Articles about a general subject, such as information technology or taxation, are left out: like a period, a subject never happened.

### The starting list is a mix
No complete list of events exists. The start is Wikipedia's curated "vital articles", filtered down to real events, plus the biggest events asked for region by region. The second part is there because the first leans towards the West.

### Countries come back as a backdrop
Time runs left to right, and each world region has its own band, so the vertical position means something. Countries appear on the map, in their borders of the time.

### One model does everything
The first version used Haiku, the cheapest model, for the bulk, and Sonnet for the biggest events. Given the same hundred events, with Opus as the reference, Haiku came within a factor of two for 66% of them and Sonnet for 90%. The gap was wider on the weights of causes, which drive the colours and the consequences. Sonnet now does everything: it finds the events, describes, scores and links them.

Haiku also needed three tries at each estimate, to keep the middle one. Sonnet gives almost the same answer every time, so it is asked once.

### It reads before it judges
Exploring happens from memory, because thousands of quick estimates are enough to tell a big event from a small one. For the few hundred most important events, two things are then looked up on the web: figures (how many died or fled, or how many people a law, a regime or an invention reached), and what historians say caused it. Both are shown with their source. This moves some events up or down, and brings in causes nobody had named, so it is repeated until all of the most important ones have been checked. The thousands of smaller events rest on the model's memory alone.

Looking up and judging are separate steps. When the model did both at once, it took the first number on the page for the answer: the February Revolution shrank to its 1,300 dead, out of a country of 160 million that lost its regime. So the web step only collects, and the events are then scored side by side with the figures at hand.

A source that does not mention a cause proves nothing against it. Causes are only weighed down by what historians say.

### Colour is lineage, icons are types
As in the music graph, colour depends on where an event comes from. The rule is that the more one event owes to another, the closer their colours should be, and that events with nothing in common should look different. No simple formula does both well, so the colours are solved for: linked events pull each other together in proportion to the weight of the link, unrelated ones push each other apart, and the colours are where this settles. It takes every cause into account, not only the strongest. Lightness varies as well as hue, so that it also works for colour-blind readers. Events linked to nothing are grey. With thousands of events and only a few dozen colours that the eye can tell apart, two events far apart in time may share a colour without being related.

The first version coloured events by type, with only three types. That said little about how history connects, and "change" covered too much. There are now eleven types, each with its own icon: war, uprising, repression, rule and elections, treaty and new state, law and reform, economy, famine and disease and disaster, invention, ideas and books and systems, society and movements.

### Zooming in goes deeper
The row for worldwide events sits in the middle, because most links go to or from it.

Six thousand names do not fit on a screen. From afar only the biggest events are more than dots, and the smaller ones appear with their names as you zoom in, like towns on a map. Recent centuries get more room than ancient ones, because far more is known about them.

### A lens redraws the picture
Fading everything but the inventions would leave a few bubbles on an empty page. Looking at one type or one place redraws the picture around it, and sizes are compared within the view. Colours stay the same as in the full view.

The map shows the states of the time, but the list of countries is today's, because people look for Pakistan or Czechia and not for the British Raj or Austria-Hungary. An event belongs to a country when people living on its present land were directly affected. Sizes remain a share of humanity, so in the view of a small country the world wars still tower over its own events.

Causes rarely stay within one type: a law leads to a war that leads to a law. When the chain between two visible events goes through hidden ones, a dashed line joins them, and its weight is what is left after multiplying the weights along the way.

## What to keep in mind when reading it

- **The numbers are estimates by a language model,** steadied by fixed reference events and by figures found online. A source gives a death toll or a number of displaced; how many more lives changed, and how much, is still the model's estimate. Read them as orders of magnitude, good for comparing, not for quoting.
- **The reference events are a judgement call.** Changing them moves everything else.
- **Small peoples weigh little.** Sizing by share of humanity favours China, India, Russia and the world wars. An atrocity that destroyed a small people can fall below the cutoff. That follows from the choice of measure and says nothing about how grave it was.
- **What builds up slowly has a vague date.** A slow change is drawn where it set in, although most of its effect came later.
- **Causes are simplified.** Historians argue about most of these links; the graph shows the widely accepted ones.
- **A weight is a thought experiment.** Nobody can rerun history without the First World War. The weights rank causes sensibly; a few points of difference mean nothing.
- **A colour is a hint.** Hundreds of events share a few dozen shades one can tell apart, so two events of the same colour are probably related, and the lines say how.
- **Old borders are approximate.** Colonies are often grouped, some states are missing in some years, and peoples without a state do not appear.
- **The far past is thin.** Before writing there are few events to name, their dates can be off by centuries, and their numbers are guesses on top of guesses. The atlas of borders starts in 3400 BCE.
- **Coverage follows what is written in English.** Asking region by region reduces that bias without removing it.
