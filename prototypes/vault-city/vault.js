// A complete, entirely invented vault. Every person, place, organization, title and author here is fictional.
// The owner is never named; notes are in the first person. Links are written one way; the reader makes them two-way.
export const TODAY = '2026-12-22';
export const secretsHeld = 7; // a count only, never any contents
export const records = [];

const Y = d => !d ? undefined : d.length === 5 ? '2026-' + d : d;              // '03-14' means 2026-03-14
const ids = s => s ? s.split(' ') : [];
const later = (...ds) => ds.filter(Boolean).sort().pop();
/** one record. extra.e = last edited, when that differs from the day it was written */
const put = (type, id, title, status, date, links, text, { e, ...x } = {}) => {
  for (const f of ['due', 'completedOn', 'reviewOn', 'resolveBy', 'deadline', 'lastContact']) if (x[f]) x[f] = Y(x[f]);
  date = Y(date);
  records.push({ id, type, title, text, date, edited: later(Y(e), x.completedOn, ...(x.facts || []).map(f => f.date), date), status, links: ids(links), ...x });
};
const of = type => (...a) => put(type, ...a);

// ---------------------------------------------------------------- projects
const project = of('project');
project('p-bakery', 'Open Kettle & Cleat', 'active', '02-22', 'a-learning a-money a-town g-open g-loan v-craft v-neighbours o-council o-mill o-roast o-union',
  "Turn the old ship chandlery at 4 Net Loft Lane into a bakery-cafe with twelve seats and one brick oven. Done means open five mornings a week. Opening day is set for 13 February.", { e: '12-21', deadline: '2027-02-13', phase: 'Test bakes and final inspections' });
project('p-boat', 'Restore Tansy', 'active', '01-05', 'a-learning g-launch v-craft v-outdoors o-yard o-harbour',
  "Tansy is a 5.5 metre gaff sloop from 1968 that I bought from Oskar last autumn. New planks, new ribs, a quiet motor, then back in the water with all four of us on board.", { e: '12-20', deadline: '2027-05-08', phase: 'Paint and deck, in the shed until April' });
project('p-course', 'Pass the coastal navigation course', 'active', '08-24', 'a-learning g-skipper o-college v-curiosity',
  "Thursday evenings at Strandgate from September to March, with a written exam and a chart exam at the end. I want to take Tansy past Lantern Head without guessing.", { e: '12-08', deadline: '2027-03-18', phase: 'Module one done, tidal streams next' });
project('p-garden', 'Plant the orchard corner', 'active', '01-24', 'a-town g-orchard v-neighbours v-outdoors o-garden',
  "Twelve fruit trees in the windy north corner of the Rope Walk garden, seven of them grafted by us in March. The last five go in before the end of February.", { e: '12-10', deadline: '2027-02-28', phase: 'Seven trees planted, five to go' });
project('p-loft', 'Loft room for Mum', 'paused', '04-06', 'a-home a-family g-loft v-family',
  "Make the loft at Herring Steps into a proper room so Mum can stay for weeks instead of nights. Paused in August until the shop has its first three months behind it.", { e: '10-03', phase: 'Survey done, no building yet' });
project('p-race', 'Run the Lantern Head half', 'done', '03-02', 'a-health g-half h-tuulikki h-teo o-runners v-outdoors',
  "Twenty-one kilometres out to the lighthouse and back on 20 September. I finished in 2:04:31 with Tuulikki two steps ahead of me the whole way.", { e: '09-27', deadline: '09-20' });
project('p-book', "Wanda's recipe book", 'done', '01-11', 'a-family g-recipes v-family',
  "Collect thirty of Grandma's recipes, test each one, and print them in time for her 85th birthday in June. Forty copies went out and two came back with corrections.", { e: '07-02', deadline: '06-13' });
project('p-ovendays', 'Shared oven days', 'planning', '11-16', 'a-town g-ovendays v-neighbours o-garden o-council',
  "Once a month from next summer, neighbours bring their own dough and share one hot oven. Still working out where, who lights it and what the insurance says.", { e: '12-10', deadline: '2027-06-19', phase: 'Asking around' });

// ---------------------------------------------------------------- areas
const area = of('area');
area('a-family', 'Family', 'active', '01-02', 'v-family', "Teo, the children, Mum, Kazik and Grandma. Most of what goes wrong here goes wrong because nobody wrote it on the kitchen calendar.", { standard: 'Dinner together at least four evenings a week, and a call to Grandma every Sunday.', review: 'monthly', e: '12-13' });
area('a-health', 'Health and running', 'active', '01-02', 'v-outdoors', "Knees, sleep and an hour outside. Early baking starts eat the sleep first, so that is the number I watch.", { standard: 'Three runs a week and in bed by half past nine before a bake.', review: 'weekly', e: '12-11' });
area('a-home', 'Home upkeep', 'active', '01-02', 'v-family', "9 Herring Steps: narrow, damp on the sea side, and good once the stove is lit.", { standard: 'Nothing leaks, and no repair waits longer than a season.', review: 'quarterly', e: '11-08' });
area('a-money', 'Money', 'active', '01-02', 'v-honesty o-union h-anneke', "Household account, shop account and the boat jar, kept apart on purpose.", { standard: 'Three months of household costs untouched, and the books closed by the fifth.', review: 'monthly', e: '12-07' });
area('a-learning', 'Craft and learning', 'active', '01-02', 'v-curiosity v-craft', "One subject at a time with my hands and one with my head. This winter it is dough and tides.", { standard: 'A written note for every test bake, including the bad ones, and two study evenings a week.', review: 'weekly', e: '12-12' });
area('a-town', 'Town and neighbours', 'active', '01-02', 'v-neighbours o-garden', "The garden, the lane and the people I see on it every day.", { standard: 'One useful thing a month that has nothing to do with the shop.', review: 'quarterly', e: '12-13' });

// ---------------------------------------------------------------- organizations
const org = of('organization');
org('o-yard', 'Treskillick Boatyard', 'company', '01-05', 'h-morwenna h-haruto', "Two sheds and a slipway at the end of the quay. Morwenna lets me work in the small shed for a day rate and a loaf.", { e: '12-05' });
org('o-council', 'Port Elsin Town Council', 'government', '02-24', 'h-dilnoza h-sandoval', "Handles change of use, food premises and the pavement licence. The counter is open mornings only, so go before ten.", { e: '12-09' });
org('o-harbour', 'Port Elsin Harbour Office', 'government', '01-08', 'h-bettina', "Moorings, slip bookings and the notice board with the real tide times.", { e: '10-29' });
org('o-college', 'Strandgate Evening College', 'institution', '05-06', 'h-ravindra', "Evening classes above the old customs hall. Also ran the hygiene course and tested the garden soil.", { e: '09-10' });
org('o-garden', 'Rope Walk Community Garden', 'community', '01-24', 'h-paloma h-cuthbert h-siobhan', "Thirty-one beds, one tap and a shed with a good kettle, on the strip where rope used to be made.", { e: '12-12' });
org('o-mill', 'Tullivar Mill', 'company', '03-19', 'h-eamon', "Small stone mill two valleys inland. Delivers on Wednesdays if the order is in by Monday noon.", { e: '12-07' });
org('o-roast', 'Gannet Street Roastery', 'company', '04-22', 'h-mahlet', "Mahlet's roastery, four doors from the fish market. She roasts on Tuesdays and the whole street knows it.", { e: '11-24' });
org('o-runners', 'Port Elsin Dawn Runners', 'community', '01-15', 'h-tuulikki', "Meets by the ferry ramp at six. Nobody is left behind on the lighthouse hill.", { e: '10-18' });
org('o-union', 'Elsin Sound Credit Union', 'nonprofit', '03-04', 'h-anneke', "Holds the shop account and the fit-out loan of 18,000 over five years.", { e: '12-02' });

// ---------------------------------------------------------------- people. facts: 'MM-DD what I learned', separated by |
const facts = s => s.split(' | ').map(f => ({ date: Y(f.slice(0, 5)), text: f.slice(6) }));
const person = (id, name, relationship, date, last, links, text, likes, fs, status = 'confirmed', e) =>
  put('person', id, name, status, date, links, text, { relationship, lastContact: last, interests: likes ? likes.split(', ') : [], facts: facts(fs), e });
person('h-teo', 'Teodor Lundvik', 'Partner', '01-02', '12-22', 'a-family p-bakery p-boat p-loft h-ines h-bram', "Engineer on the Fallow Island ferry, one week on early shift and one on late. He built the first proving box out of a wardrobe.", 'ferry engines, chess by post, smoked fish', "01-18 Would rather hear a problem early than solved | 03-28 Has the second key to Net Loft Lane | 06-13 Cried at Grandma's speech and does not mind who knows | 09-04 On the early shift every other week until spring | 11-30 Asked for one evening a week with no shop talk");
person('h-ines', 'Ines Lundvik', 'Daughter, 10', '01-02', '12-22', 'a-family h-teo p-boat p-garden', "Ten, precise, and in charge of the tide board in our hallway. She named the brick oven Auntie.", 'knots, drawing maps, swimming', "02-08 Can tie a bowline behind her back | 04-19 Wants to learn chart symbols with me | 07-19 Sold every seedling on the open day stall | 10-31 Named the oven Auntie | 12-14 Changed her mind about violin, wants the accordion");
person('h-bram', 'Bram Lundvik', 'Son, 6', '01-02', '12-22', 'a-family h-teo', "Six. Asks the best questions at the worst times and eats only the middle of the bread.", 'digging, crabs, lids', "03-22 Afraid of the electric mixer, fine with the oven | 08-09 Slept through the whole ferry crossing | 11-09 Lost his first tooth in a test bun");
person('h-halina', 'Halina Wierzbak', 'Mother', '01-02', '12-20', 'a-family p-loft p-book h-wanda h-kazik', "Mum lives three hours inland and comes by coach. She says the stairs are fine, and she holds the rail with both hands.", 'crosswords, mending, radio plays', "02-15 Left knee is worse in the cold | 04-06 Would stay longer if she had a door that closes | 06-12 Knows which of Grandma's recipes are really her own | 10-04 Booked for a knee check in January | 12-13 Arriving on the 23rd with two bags and the big pot");
person('h-kazik', 'Kazik Wierzbak', 'Brother', '01-02', '12-13', 'a-family p-book h-halina', "Two years younger, drives a delivery van and phones from lay-bys. He typed up half of the recipe book.", 'photography, cycling, old radios', "02-22 Typed eleven recipes in one weekend | 06-13 Took the only good photo of all four generations | 09-13 Has a new flat with a spare sofa bed | 12-13 Will drive Grandma over for the opening");
person('h-wanda', 'Wanda Wierzbak', 'Grandmother, 85', '01-02', '12-20', 'a-family p-book h-halina', "Measures in cups that no longer exist and corrects everyone's dumplings. Hears better in the mornings.", 'card games, pickling, hymns', "01-11 Agreed to the book if nobody calls it her legacy | 02-15 The poppy seed roll came from a neighbour, not from her mother | 03-29 Uses potato water in the rye | 06-13 Turned 85 | 11-01 Prefers calls before eleven | 12-13 Wants the first loaf, not a slice");
person('h-folasade', 'Folasade Okunrinde', 'Baking partner at Kettle & Cleat', '01-19', '12-21', 'p-bakery h-greta a-learning', "We met on the pastry bench at the hotel. She owns a third of the shop, does the pastry and tells me when a loaf is only nearly good.", 'laminated dough, choir, second-hand coats', "01-19 Said yes before I finished the question | 03-27 Allergic to walnuts, so none in the shop | 05-20 Sings alto on Wednesday evenings | 08-26 Can only start after seven on school days | 11-28 Wants cardamom buns on the opening menu | 12-21 Away from the 24th to the 28th");
person('h-tamsin', 'Tamsin Orrock', 'Landlord at 4 Net Loft Lane', '02-21', '12-08', 'p-bakery', "Her father ran the chandlery until 2019. She keeps the rent fair and wants the old rope drum to stay in the window.", 'local history, wild swimming', "02-21 The building has been empty since 2019 | 03-27 The rope drum stays in the window | 07-15 Paid for half of the new drain | 12-08 Coming to the family bake in February");
person('h-dilnoza', 'Dilnoza Karimbek', 'Food premises officer at the town council', '05-13', '12-18', 'p-bakery o-council', "Straight answers, no surprises. She sends her notes the same afternoon and expects the same back.", 'chess, long train journeys', "05-13 Wants the handwash basin within five steps of the bench | 09-16 Accepts photos for small fixes | 12-18 Final visit booked for 21 January");
person('h-rui', 'Rui Tavarede', 'Oven builder', '04-30', '11-12', 'p-bakery p-ovendays', "Built our oven in nine days with one helper and no drawings I could read. Third generation of brick ovens.", 'lime mortar, football, river fishing', "04-30 Only works with bricks he has knocked together himself | 09-28 Brings his own soup | 10-10 Closed the dome with a brick from his grandfather's oven | 11-12 Looked at our two cracks and called them wrinkles");
person('h-anneke', 'Anneke Vosmeer', 'Bookkeeper', '03-04', '12-16', 'p-bakery a-money o-union', "Keeps the books for half the quay. Replies in numbered lists.", 'ice skating, spreadsheets, rhubarb', "03-04 Charges by the quarter, not by the hour | 07-07 Found the double deposit on the fridge | 10-06 Wants receipts photographed the same day | 12-09 Year-end papers due to her on 8 January");
person('h-pradeep', 'Pradeep Nallavan', 'Electrician', '06-02', '12-18', 'p-bakery', "Did the whole rewire and labelled every breaker in block capitals. Takes on nothing he cannot finish the same month.", 'badminton, amateur radio', "06-02 Did not like the old fuse board at all | 08-13 Ran a spare line to the window for later | 12-04 Tested thirteen of fourteen circuits, one label missing");
person('h-mahlet', 'Mahlet Tesfalidet', 'Coffee roaster', '04-22', '11-24', 'p-bakery o-roast', "Roasts lighter than I expected and was right about it. Lent us a grinder for the test mornings.", 'pottery, hill walking', "04-22 Tastes everything with bread, never alone | 09-02 Offered training for two people | 11-24 The house blend is ready, she calls it Slack Tide");
person('h-sione', 'Sione Fakatoa', 'Joiner', '05-27', '12-15', 'p-bakery p-loft', "Making our counter from the old chandlery shelves. Also measured the loft and shook his head at the stairs.", 'rowing, ukulele, dovetails', "05-27 Found pitch pine under four coats of paint | 07-22 Thinks the loft stair can turn left instead | 10-21 Works with the radio off | 12-09 Counter top arrives on 11 January");
person('h-greta', 'Greta Pikelis', 'First hire at Kettle & Cleat', '10-22', '12-19', 'p-bakery h-folasade', "Nineteen, unhurried, and remembers every order. Starts with weekend shifts in February.", 'skateboarding, crime novels, sourdough', "10-22 Asked better questions than I did | 11-28 Handled the queue alone while I burned the rolls | 12-05 Exams finish on 29 January");
person('h-yusra', 'Yusra Benhalim', 'Sign painter', '07-29', '12-10', 'p-bakery', "Paints by hand with a stick to rest her wrist on. Has done nearly every shopfront on Gannet Street.", 'lettering, tide pools', "07-29 Wants the name to follow the curve of the window | 10-14 Suggested deep teal instead of navy | 12-10 Needs three dry days above eight degrees");
person('h-eamon', 'Eamon Tullivar', 'Miller', '03-19', '12-16', 'p-bakery o-mill s-rye', "Runs the mill his aunt left him. Will talk about water levels until somebody stops him.", 'old waterwheels, fiddle, barn owls', "03-19 Grinds rye coarser if you ask twice | 06-24 Lost a week of milling to low water | 11-03 Offered us the 25 kilo price at half a pallet | 12-11 Closed from 24 December to 4 January");
person('h-morwenna', 'Morwenna Treskillick', 'Boatbuilder who runs the yard', '01-05', '12-19', 'p-boat o-yard', "Teaches by handing me the tool and walking away. Her grandfather may have planked Tansy.", 'clinker boats, seed catalogues, brass bands', "01-05 Thinks her grandfather planked Tansy | 03-07 Never glues what can be riveted | 07-04 Can hear when a rib is about to crack | 10-24 The small shed is ours until the end of April | 12-12 Has a second-hand bronze stem fitting for us");
person('h-haruto', 'Haruto Shimamori', 'Sailmaker', '02-12', '11-19', 'p-boat o-yard', "Works in the loft above the big shed. He is patching the old tan mainsail because the cloth is still good.", 'kite building, noodles, cloud photographs', "02-12 Says the old mainsail has ten years left | 05-30 Wants Tansy's boom length before he cuts anything | 11-19 New jib will be ready in March");
person('h-oskar', 'Oskar Fjellbrandt', "Tansy's previous owner", '01-05', '11-15', 'p-boat', "Seventy-nine and sailed Tansy for forty-five summers. I visit with photos and he tells me what I have done wrong, kindly.", 'log books, strong coffee, weather', "01-05 Kept a log for every trip since 1978 | 05-10 The patch near the mast is from a collision with a buoy | 08-02 Has not been on the water for three years | 11-15 Would like to be on board at the launch");
person('h-bettina', 'Bettina Grausch', 'Berths and moorings at the harbour office', '01-08', '10-29', 'p-boat p-course o-harbour', "Knows every mooring by the owner's worst habit. Wrote the piece on Skerry Gap that our tutor hands out.", 'sea birds, knitting, tide tables', "01-08 Waiting list for the inner moorings is two years | 06-30 Put us on the list for berth 14 | 10-29 Slip bookings for May open on 1 February");
person('h-ravindra', 'Ravindra Seneviro', 'Navigation tutor', '09-10', '12-17', 'p-course o-college', "Thirty years on coastal freighters and still sharpens his pencil before every line. Never says a wrong answer is wrong, only asks for the depth.", 'charts, cricket on the radio, ginger tea', "09-10 Marks in green ink | 10-15 Lost a friend at Skerry Gap, so he teaches that part slowly | 12-10 Practice paper back in the second week of January");
person('h-chiamaka', 'Chiamaka Obidike', 'Study partner on the navigation course', '09-17', '12-17', 'p-course h-ravindra', "Vet by day. We do the chart exercises at my kitchen table and she beats me on tidal curves every time.", 'kayaking, horses, quizzes', "09-17 Is learning for a kayak trip round Fallow Island | 11-05 Uses a rhyme for the light patterns | 12-10 Free on Sunday afternoons in January");
person('h-paloma', 'Paloma Arrizaga', 'Coordinator of the Rope Walk garden', '01-24', '12-19', 'p-garden p-ovendays o-garden', "Runs the garden from a notebook with a rubber band round it. Taught fourteen of us to graft in one afternoon.", 'heritage apples, folk dancing, compost', "01-24 Has wanted trees in that corner for six years | 03-14 Keeps the grafting knives herself, for good reason | 08-22 Lost two beds to the August storm | 12-19 Nursery van brings the last five trees on 9 February");
person('h-cuthbert', 'Cuthbert Amponsem', 'Beekeeper at the garden', '02-07', '12-12', 'p-garden o-garden', "Retired bus driver with three hives behind the shed. He moves slowly on purpose and it works on people too.", 'bees, highlife records, dominoes', "02-07 Three hives, one of them bad-tempered | 05-23 Wants early blossom nearest the hives | 09-26 Gave us eleven jars for the shop | 12-12 Hives wrapped for winter");
person('h-siobhan', 'Siobhan Varga', "Ines's teacher, runs the school bed", '02-03', '12-11', 'p-garden p-book h-ines o-garden', "Runs the school bed at the garden and records family stories with her class. Her interview questions saved the recipe book.", 'oral history, bread, terrible puns', "02-03 Gave me her list of interview questions | 05-05 Her class adopted two of the trees | 12-11 Wants to bring twenty-two children to see the oven");
person('h-tuulikki', 'Tuulikki Aaltovirta', 'Running friend', '01-15', '12-20', 'p-race a-health o-runners', "Runs next to me at six in the morning and lets me be quiet. Works nights at the lighthouse museum archive.", 'saunas, maps, liquorice', "01-15 Never looks at her watch on hills | 05-31 Broke a toe on her own doorstep | 09-20 Ran the half in 2:04:29 | 12-13 Wants to try the coast path in April");
person('h-noor', 'Noor Hadziselim', 'Neighbour and friend at number 11', '01-02', '12-16', 'a-home a-family p-bakery', "Has our spare key and we have hers. Collects the children when a bake runs late and will not take money for it.", 'jigsaws, tomatoes, late films', "01-30 Watched the children on the night the pipe burst | 06-06 Her tomatoes always beat ours | 11-28 Brought nine neighbours to the test bake | 12-10 Working nights until the new year");
person('h-petra', 'Petra from the ferry queue', 'Met once, may keep an oven on Fallow Island', '08-09', '08-09', 'p-ovendays e-fallow', "Said her street on Fallow Island shares an old bread oven. I did not get her surname, so ask at the ferry kiosk.", 'bread', "08-09 Her street lights the oven on the first Saturday of the month", 'unconfirmed', '11-18');
person('h-lucan', 'Lucan at the timber yard', 'Name on a phone message, not sure of the spelling', '04-15', '04-15', 'p-boat', "Rang about larch offcuts. Might be Lucan or Lucian, and might be the owner's son.", '', "04-15 Has air-dried larch, three years old", 'unconfirmed');
person('h-abiola', 'Mr Abiola from the net loft upstairs', 'Tenant above the shop', '05-29', '11-02', 'p-bakery', "Stores nets on the top floor and comes by about twice a month. We have only spoken on the stairs.", '', "05-29 Uses the loft for nets, not for living | 11-02 Did not mind the smoke from the first fires", 'unconfirmed');
person('h-sandoval', 'Dr Sandoval-Riis', 'Signed the council letter about the flue', '07-10', '07-10', 'p-bakery o-council', "Name at the bottom of the letter about flue height. Not clear if this is an inspector or an outside adviser.", '', "07-10 Asked for the flue to end one metre above the ridge", 'unconfirmed');
person('h-imke', 'Imke, parent from the school gate', 'Offered help with the shared oven', '12-04', '12-04', 'p-ovendays', "Overheard me talking about oven days and said she used to do event insurance. Has a boy in Bram's class, I think.", 'insurance, of all things', "12-04 Offered to read the insurance papers", 'unconfirmed');
person('h-dov', 'Dov who delivered the mixer', 'Driver, possibly also repairs mixers', '09-08', '09-08', 'p-bakery', "Noticed the belt was wrong before I did and wrote a number on the box. I have not called it yet.", '', "09-08 Says the belt should be replaced every two years", 'unconfirmed');

// ---------------------------------------------------------------- sources (status = what kind of source it is)
const src = (id, title, kind, date, author, year, links, text, e) => put('source', id, title, kind, date, links, text, { author, year, e });
src('s-slowdough', 'Long Dough for Small Ovens', 'book', '01-09', 'Ottoline Brackvedt', 2019, 'p-bakery', "The chapter on holding dough at eight degrees changed how I plan a whole night. Her oven is half the size of ours, so I scale the times.", '12-11');
src('s-twelve', 'The Twelve-Table Cafe', 'book', '02-25', 'Ignatius Morrowby', 2021, 'p-bakery a-money', "Honest numbers from a cafe that nearly closed twice. He says the third month is the one to save for.");
src('s-damp', 'What a Damp Cellar Does to Flour', 'article', '04-08', 'Perpetua Lindqvance', 2023, 'p-bakery o-mill', "Flour stored above 65 percent humidity takes on enough water to spoil a recipe within ten days. Our cellar measured 71 in April.");
src('s-counter', 'Quarter Past Five 41: the first ninety days', 'podcast', '10-26', 'Zubeida Marchettel', 2025, 'p-bakery', "Two owners compare diaries from opening week. Both wished they had started with a shorter menu.");
src('s-fitout', 'Small Food Premises: a fit-out guide', 'report', '03-31', 'Port Elsin Town Council', 2024, 'p-bakery o-council h-dilnoza', "Forty pages, and pages 11 to 19 are the ones that matter: basins, surfaces, drains and light.");
src('s-heat', 'Heat, Brick and Patience', 'talk', '05-14', 'Rui Tavarede', 2026, 'p-bakery p-ovendays h-rui', "Rui's evening talk at the garden shed about drying a brick oven. He passed round a brick that had cracked because someone hurried.");
src('s-pricing', 'Pricing a Loaf Without Guessing', 'article', '08-19', 'Caspian Thornhollow', 2022, 'p-bakery a-money h-anneke', "Work out labour per loaf first and flour last. I redid our sheet his way and the rye went up by a fifth.");
src('s-rye', 'Rye at the Edge of the Sea', 'book', '01-31', 'Solvei Aaskardal', 2016, 'p-bakery p-book', "Half travel diary, half rye manual. The scalded rye on page 88 is close to Grandma's.", '12-06');
src('s-hygiene', 'Food Hygiene for Small Kitchens', 'course', '05-06', 'Strandgate Evening College', 2026, 'p-bakery o-college', "Three evenings and a test in May. The cooling chart is now taped inside the store cupboard.");
src('s-crumb', 'Crumb and Ledger 12: hiring your first baker', 'podcast', '09-30', 'Obafemi Strandqvist', 2024, 'p-bakery h-greta', "Pay for the trial shift, and let the person see you make a mistake. I did both with Greta.");
src('s-clinker', 'Clinker Repairs in a Cold Shed', 'book', '01-06', 'Aldous Penhallorin', 1987, 'p-boat', "Morwenna's own copy, with her notes in the margins disagreeing with him. The drawings of scarf joints are the best I have seen.");
src('s-steam', 'Steaming Ribs with a Wallpaper Steamer', 'article', '06-10', 'Greer Onslowe', 2018, 'p-boat', "An hour per inch of thickness and ten seconds to bend it. The plastic tube worked better than our wooden box.");
src('s-gaffers', 'Forty Years of Small Gaffers', 'talk', '03-20', 'Morwenna Treskillick', 2026, 'p-boat h-morwenna', "Slides from the yard going back to her grandfather. Slide 31 shows a hull that could be Tansy's sister.");
src('s-survey', 'Hull survey of Tansy', 'report', '01-19', 'Lorcan Abernethick', 2026, 'p-boat', "Four soft planks on the port side, nine cracked ribs, sound keel. He would buy her himself if he had the winter free.");
src('s-caulk', 'Bedding, Caulking and Other Quiet Work', 'book', '09-05', 'Philippa Drummonby', 1994, 'p-boat', "Short book about slow jobs. She is right that the cotton should go in with a sound, not a thud.");
src('s-motors', 'Quiet Motors for Boats Under Six Metres', 'article', '05-02', 'Henrike Vollenaarsen', 2024, 'p-boat', "Compares seven small electric motors in flat water and against a two knot stream. The range falls by more than half in the stream.", '12-06');
src('s-slipway', 'The Slipway Hour: painting in winter', 'podcast', '11-21', 'Fintan Okoro-Lisle', 2025, 'p-boat', "Warm the paint, not the shed. He also says to stop at three in the afternoon because of the dew.");
src('s-timber', 'Timber stock and drying times', 'report', '02-19', 'Treskillick Boatyard', 2026, 'p-boat o-yard', "One page from the yard wall that I copied by hand. Larch at three years, oak at one year per inch.");
src('s-navcourse', 'Coastal Navigation, evening module one', 'course', '09-10', 'Ravindra Seneviro', 2026, 'p-course h-ravindra o-college', "Charts, bearings, lights and buoys. My folder is already thicker than the shop's.", '12-08');
src('s-tides', 'Tides for People Who Hate Tables', 'book', '09-18', 'Marguerite Eskeland-Roe', 2012, 'p-course', "Explains tidal curves with a bathtub and a bath toy. Ines read it before I did.", '12-07');
src('s-skerry', 'Reading Skerry Gap at half ebb', 'article', '10-15', 'Bettina Grausch', 2025, 'p-course p-boat h-bettina', "Four pages on the gap everybody here is afraid of. The stream turns forty minutes before the tide table says so.");
src('s-groundings', 'Three Groundings and What They Taught Me', 'talk', '11-12', 'Ravindra Seneviro', 2026, 'p-course h-ravindra', "He told the class about three times he touched bottom. In all three he had been sure of his position.");
src('s-approaches', 'Harbour approaches: changes for 2026', 'report', '09-24', 'Port Elsin Harbour Office', 2026, 'p-course p-boat o-harbour', "Two buoys moved and one light now flashes twice. I corrected my chart in pencil and then in ink.");
src('s-orchard', 'An Orchard in a Windy Corner', 'book', '02-01', 'Thaddeus Umbermill', 2009, 'p-garden', "Plant small, stake low and accept a lean. He lost a third of his first trees and lists every one.");
src('s-grafting', 'Grafting day, step by step', 'article', '03-10', 'Paloma Arrizaga', 2026, 'p-garden h-paloma', "Paloma's two pages for the grafting afternoon, with drawings by the school bed children.");
src('s-understorey', 'Under Small Trees 7: salt wind and young trees', 'podcast', '04-25', 'Nkechi Falkenrath', 2023, 'p-garden', "A nursery grower on the west coast plants a hedge two years before the trees. We are doing both at once and hoping.");
src('s-soil', 'Soil test for the Rope Walk beds', 'report', '03-25', 'Strandgate Evening College', 2026, 'p-garden o-college o-garden', "Low in potassium and saltier along the north wall. Seaweed is fine if it is rinsed first.");
src('s-unhurried', 'The Unhurried Half', 'book', '03-04', 'Leopold Achterberg-Nunes', 2020, 'p-race a-health', "A sixteen week plan for people with jobs and knees. I used it with one easy run swapped for hills.");
src('s-hills', 'Running Hills When You Live at Sea Level', 'article', '04-29', 'Saoirse Valtonby', 2023, 'p-race', "Shorter steps, eyes up, same effort rather than same speed. The lighthouse hill stopped being a wall.");
src('s-easymiles', 'Slow Lap Radio 88: sleep and early shifts', 'podcast', '06-17', 'Dagny Ferrolhosen', 2024, 'p-race a-health', "Shift workers who train. The nurse who counts sleep by the week instead of by the night made the most sense.");
src('s-kitchens', 'Kitchens Our Grandmothers Ran', 'book', '01-13', 'Ludmila Czarnowiecka-Holt', 2004, 'p-book h-wanda', "Forty kitchens in photographs and recipes in the women's own words. This is why Grandma's book has no corrected grammar.");
src('s-interview', 'How to Interview Your Own Family', 'talk', '02-03', 'Siobhan Varga', 2026, 'p-book h-siobhan', "Ask about the room before you ask about the recipe. Leave the recorder running while the kettle boils.");
src('s-insulating', 'Insulating a Roof You Can Barely Stand In', 'article', '04-21', 'Emeka Thistlewood', 2021, 'p-loft', "Wood fibre between the rafters and a gap for air behind it. He shows the cold spots with a borrowed heat camera.");
src('s-loftsurvey', 'Loft survey, 9 Herring Steps', 'report', '07-22', 'Iolanthe Brackmoor', 2026, 'p-loft a-home h-sione', "The joists will carry a room if we double every second one. The stair is the hard part, not the roof.");
src('s-breadday', 'Bread Day: village ovens and who kept them', 'book', '11-16', 'Benedikta Holmqvander', 2011, 'p-ovendays', "Every village had one person who decided the order of baking, and it was never the owner of the oven.", '12-10');
src('s-shared', 'Shared ovens in four coastal towns', 'report', '11-29', 'Ffion Caradelle', 2023, 'p-ovendays o-council', "Three of the four are still running. The one that stopped had a rota with no name against the ashes.");

// ---------------------------------------------------------------- claims (status = how I hold it)
const claim = (id, title, kind, date, confidence, links, text, x = {}) => put('claim', id, title, kind, date, links, text, { ...(confidence == null ? {} : { confidence }), ...x });
claim('c-overnight', 'An overnight proof always beats a same-day one', 'belief', '02-04', .55, 's-slowdough x-bake9 p-bakery', "Deeper taste and an easier morning. I believed this fully until the tin loaves in December.", { contradicts: 'c-sameday', e: '12-20' });
claim('c-sameday', 'Tin loaves taste as good after four warm hours', 'hypothesis', '12-19', .6, 'x-blind p-bakery h-folasade', "Six people could not tell the two apart in a blind tasting, and two preferred the short one.", { contradicts: 'c-overnight' });
claim('c-electric', 'A small electric motor is enough for Tansy', 'belief', '05-03', .5, 's-motors d-motor p-boat', "For getting off the mooring and back in light wind it is plenty, and we would hear the birds.", { contradicts: 'c-stream', e: '12-06' });
claim('c-stream', 'Skerry Gap needs more push than a small motor has', 'belief', '10-16', .7, 's-skerry p-course p-boat', "The stream runs at three knots at half ebb. A two kilowatt motor would hold us still at best.", { contradicts: 'c-electric' });
claim('c-humidity', 'Flour keeps badly above 65 percent humidity', 'fact', '04-09', .85, 's-damp p-bakery', "The cellar sample took on enough water in nine days to change the dough. The store room upstairs stays at 54.");
claim('c-thirdmonth', 'The third month is the hardest for a new cafe', 'belief', '02-28', .6, 's-twelve s-counter p-bakery', "Opening money is spent, friends have all visited once, and the habits of the street have not formed yet.");
claim('c-shortmenu', 'Eight things on the menu are enough to open with', 'belief', '10-27', .75, 's-counter p-bakery h-folasade', "Both cafes in the episode cut their list in the second week. We can add, but taking away looks like failing.");
claim('c-smallfires', 'Twelve small fires dry an oven better than one big one', 'fact', '11-12', .9, 's-heat h-rui p-bakery', "We did all twelve and have two hairline cracks. The oven in Rui's photo had one large fire and a gap you could post a letter through.");
claim('c-labour', 'Labour costs more than flour in every loaf we sell', 'fact', '08-20', .95, 's-pricing h-anneke p-bakery', "Even in the seeded rye, flour is less than a quarter of the cost.");
claim('c-potato', 'Potato water keeps rye soft for a day longer', 'hypothesis', '03-30', .65, 'h-wanda p-book p-bakery s-rye', "Grandma swears by it. My own loaves were softer on day three, but I only tested two.");
claim('c-larch', 'Larch lasts longer than oak in thin planks', 'belief', '02-20', undefined, 's-timber h-morwenna p-boat d-planks', "Morwenna says so and the yard's repairs seem to agree. I have not found it written down anywhere else.");
claim('c-keel', "Tansy's keel is sound along its whole length", 'fact', '01-19', .9, 's-survey p-boat', "Lorcan tapped every hand's width and drilled two test holes. No soft wood.");
claim('c-wallpaper', 'A wallpaper steamer is enough for ribs this thin', 'fact', '07-05', .95, 's-steam e-ribs p-boat', "Eleven ribs bent, one cracked, and that one had a knot in it.");
claim('c-paint', 'Paint cures badly in the shed after three in winter', 'belief', '11-22', undefined, 's-slipway p-boat', "The dew settles on anything flat. The first coat on the thwarts stayed tacky for four days.");
claim('c-tideearly', 'The stream at Skerry Gap turns before the table says', 'fact', '10-15', .85, 's-skerry h-bettina p-course', "About forty minutes early on spring tides. Bettina watched it on sixty mornings.");
claim('c-sure', 'People run aground when they are sure, not when lost', 'belief', '11-13', undefined, 's-groundings p-course', "All three of Ravindra's stories had the same middle: nobody checked, because everybody knew.");
claim('c-hedge', 'A hedge matters more than stakes in salt wind', 'hypothesis', '04-26', .55, 's-understorey s-orchard p-garden', "Two growers say it, but both planted the hedge years before. Ours is knee high.");
claim('c-seaweed', 'Rinsed seaweed is safe for the orchard bed', 'fact', '03-26', .8, 's-soil p-garden', "The college tested one rinsed and one unrinsed sample. Only the unrinsed one raised the salt.");
claim('c-grafts', 'Seven of our ten grafts took', 'fact', '05-23', undefined, 'e-grafting p-garden h-paloma', "Counted with Paloma when the leaves opened. Two dried out and a pigeon sat on the third.");
claim('c-easyruns', 'Two easy runs make the hard one better', 'belief', '06-22', .75, 's-unhurried p-race a-health', "My hill time dropped by a minute in the five weeks after I slowed down the other days.");
claim('c-sleepweek', 'Sleep adds up over a week, not a night', 'belief', '06-18', undefined, 's-easymiles a-health', "If I get forty-six hours by Sunday I feel fine, whatever each night looked like.");
claim('c-rota', 'A shared oven fails on ashes, not on bread', 'hypothesis', '11-30', .6, 's-shared s-breadday p-ovendays', "The town that stopped had plenty of bakers and nobody named for the cleaning.");
claim('c-askroom', 'People remember recipes better through the room', 'belief', '02-16', .7, 's-interview h-wanda p-book', "Grandma could not recall the amounts until I asked where the flour bin stood.");
claim('c-stairs', 'The loft stair is a bigger job than the loft', 'fact', '07-23', undefined, 's-loftsurvey h-sione p-loft', "The survey and Sione said the same thing on the same day without speaking to each other.");
claim('c-wednesday', 'Wednesday is the quietest morning on Net Loft Lane', 'hypothesis', '03-18', undefined, 'p-bakery j-0318', "I counted people from the step on five mornings: 41 on Wednesday, 97 on Saturday.");
claim('c-gift', 'Neighbours come back when they brought something', 'belief', '12-01', undefined, 'h-noor e-neighbours p-ovendays v-neighbours', "The people who carried a jar of jam to the test bake were the ones who asked when the next one is.", { e: '12-07' });

// ---------------------------------------------------------------- decisions. None of them belongs to the busiest project.
const decision = of('decision');
decision('d-planks', "Which wood for Tansy's new planks", 'reviewed', '02-20', 'p-boat h-morwenna s-timber', "Four planks on the port side have to go. Oak is easy to buy, larch is what the hull is built from.", { options: ['Larch from the yard stock', 'Green oak from inland'], choice: 'Larch from the yard stock', reason: 'Same wood as the rest of the hull, so it will move the same way when wet.', reviewOn: '08-20', e: '08-22' });
decision('d-motor', 'Repair the old engine or fit an electric motor', 'decided', '05-09', 'p-boat h-oskar h-teo', "The old petrol engine runs one day in three. Teo can keep it alive but does not want to.", { options: ['Rebuild the petrol engine', 'Two kilowatt electric motor', 'No motor, only oars'], choice: 'Two kilowatt electric motor', reason: 'Quiet, clean in the bilge, and we only need it for the harbour.', reviewOn: '2027-06-15', e: '12-06' });
decision('d-deck', 'Canvas or plywood for the foredeck', 'open', '12-05', 'p-boat h-morwenna', "The old canvas has let water in for years, but it is how she was built. I need to choose before the deck beams are painted.", { options: ['New painted canvas over the old boards', 'Thin plywood with a painted finish'], reviewOn: '2027-01-15', e: '12-19' });
decision('d-loft', 'Start the loft now or wait until spring', 'decided', '08-16', 'p-loft h-halina h-teo a-money', "We can pay for one building job at a time, and I have energy for about half of one.", { options: ['Start in September', 'Wait until May 2027', 'Rent a room nearby for Mum'], choice: 'Wait until May 2027', reason: 'Mum said she would rather have a finished room late than live beside dust.', reviewOn: '2027-04-01' });
decision('d-distance', 'Half or full distance this year', 'reviewed', '03-02', 'p-race h-tuulikki a-health', "Tuulikki was tempted by the long one in October. I was tempted by saying yes to her.", { options: ['The half in September', 'The full distance in October'], choice: 'The half in September', reason: 'Three runs a week is what this year has room for.', reviewOn: '09-27', e: '09-27' });
decision('d-print', 'How to print the recipe book', 'reviewed', '04-28', 'p-book h-kazik', "Kazik found a printer who does small runs. I also liked the idea of a single sewn copy.", { options: ['Forty stapled copies', 'One sewn copy for Grandma', 'A shared folder and no paper'], choice: 'Forty stapled copies', reason: 'A recipe book should be allowed to get flour on it.', reviewOn: '07-01', e: '07-02' });
decision('d-rootstock', 'Which rootstock for the orchard corner', 'decided', '02-14', 'p-garden h-paloma s-orchard', "Small trees are easier to pick and net. Bigger roots hold better in a north wind.", { options: ['Dwarf stock with permanent stakes', 'Half-size stock, staked for three years'], choice: 'Half-size stock, staked for three years', reason: 'The corner gets the worst of the wind and nobody will check stakes for ever.', reviewOn: '2027-10-01' });
decision('d-place', 'Where the shared oven should stand', 'open', '11-30', 'p-ovendays h-paloma o-garden o-council', "The garden has water and a shed but a narrow gate. The quay has space but needs a permit each time.", { options: ['By the garden shed', 'On the quay beside the net racks', 'A trailer that can do both'], reviewOn: '2027-01-31', e: '12-10' });

// ---------------------------------------------------------------- predictions
const guess = of('prediction');
guess('y-opening', 'We open on 13 February as planned', 'open', '11-29', 'p-bakery a-learning', "Everything late so far has been late by a week or two, and there are three weeks of slack left.", { probability: .7, resolveBy: '2027-02-13', e: '12-09' });
guess('y-hundred', 'More than 100 loaves sold in the first week', 'open', '12-02', 'p-bakery c-wednesday', "Twenty a day for five days. The test bake gave away sixty-two in one morning, but those were free.", { probability: .6, resolveBy: '2027-02-20' });
guess('y-launch', 'Tansy floats without a pump by the end of May', 'open', '10-25', 'p-boat h-morwenna', "Morwenna says every wooden boat leaks for three days. I am counting from day four.", { probability: .55, resolveBy: '2027-05-31' });
guess('y-exam', 'I pass both navigation exams first time', 'open', '11-06', 'p-course', "The written one feels safe. The chart exam depends on whether I stop rushing the last step.", { probability: .75, resolveBy: '2027-03-18', e: '12-08' });
guess('y-half', 'I finish the half in under 2:05', 'resolved', '07-12', 'p-race', "Training runs pointed to 2:06 or so on a still day.", { probability: .45, resolveBy: '09-20', outcome: 'true', e: '09-20' });
guess('y-oven', 'The oven is dry before the first of November', 'resolved', '10-11', 'p-bakery h-rui', "Rui said three weeks if the weather held. It did not hold.", { probability: .5, resolveBy: '11-01', outcome: 'false', e: '11-12' });
guess('y-trees', 'At least ten of the twelve trees leaf out in spring', 'open', '11-15', 'p-garden', "Seven are in and look firm. The last five go in late, and late trees sulk.", { probability: .65, resolveBy: '2027-05-15' });

// ---------------------------------------------------------------- ideas (status = what kind of idea it is)
const idea = of('idea');
idea('i-tideboard', 'Chalk the tide times next to the bread list', 'plan', '03-05', 'p-bakery h-ines s-approaches', "Everyone on the lane looks for the tide anyway. If it is on our wall, they read the bread as well.", { e: '12-07' });
idea('i-yesterday', 'Sell yesterday\'s bread from a named shelf', 'plan', '04-14', 'p-bakery v-neighbours', "Half price, no questions, and a word nicer than 'old'. Folasade suggested calling it the second morning shelf.");
idea('i-crewloaf', 'A loaf shaped to fit a ferry lunch box', 'plan', '05-21', 'p-bakery h-teo', "Teo's crew cut the ends off every loaf to make it fit. A short square tin would solve it.");
idea('i-ropedrum', 'Use the rope drum as the newspaper stand', 'plan', '04-02', 'p-bakery h-tamsin', "It has to stay in the window anyway, and it already turns.");
idea('i-logbook', 'Keep a log for the oven like the one for a boat', 'insight', '11-03', 'p-bakery p-boat h-oskar', "Oskar can tell me the wind on a day in 1983. I could not tell you what the oven did last Tuesday.", { e: '12-08' });
idea('i-slowlane', 'A shop is a promise about mornings', 'insight', '06-19', 'p-bakery v-craft', "People forgive a plain loaf more easily than a door that is closed when it said open.");
idea('i-twoproofs', 'Two doughs with two rhythms make an easier night', 'insight', '12-20', 'p-bakery c-sameday s-slowdough', "Rye overnight, tins in the morning. It would free one shelf in the cold store and one hour of my sleep.");
idea('i-seeds', 'Trade bread for seedlings on open day', 'plan', '07-20', 'p-garden o-garden p-bakery', "One small loaf for one tray of anything. Nobody has to count money with muddy hands.");
idea('i-names', 'Name each tree after the person who grafted it', 'plan', '03-15', 'p-garden e-grafting', "Then somebody feels responsible in August, when watering is dull.");
idea('i-spare', 'Fit a hatch where the old fuel tank was', 'plan', '09-06', 'p-boat h-teo', "The motor batteries need less room than the tank did. That leaves a dry locker for the lamp and the flask.");
idea('i-quiet', 'The best tool lesson is being left alone with it', 'insight', '03-08', 'p-boat h-morwenna', "Morwenna gave me the riveting hammer and went for tea. I learned more in that hour than in the whole book.");
idea('i-oldlog', "Copy Oskar's log books before he gives them away", 'plan', '08-02', 'h-oskar p-boat', "Forty-five summers in eleven notebooks. A photograph of each page would take one weekend.", { e: '12-09' });
idea('i-lights', 'Learn the lights by walking the harbour at night', 'plan', '10-02', 'p-course h-ines', "Six lights are visible from the end of the quay. Ines can time them while I say what they are.");
idea('i-pencil', 'Plot in pencil, decide in ink', 'insight', '10-16', 'p-course h-ravindra', "Ravindra does it on charts. It would have saved me two arguments and one wrongly ordered sink.");
idea('i-swapday', 'Is a monthly oven day enough to keep an oven warm?', 'question', '11-17', 'p-ovendays h-rui', "Brick holds heat for two days at most. Once a month means starting from cold each time.");
idea('i-ashrota', 'Put a name against the ashes before the bread', 'plan', '12-01', 'p-ovendays c-rota', "Fill in the cleaning half of the rota first, and only then open the baking slots.");
idea('i-radio', 'A one-hour radio play is the right length for a rise', 'insight', '02-27', 'a-learning h-halina', "Mum times her dough by the afternoon play. It is more reliable than the timer I keep losing.");
idea('i-bunk', 'Build a box bed under the loft slope for Mum', 'plan', '04-22', 'p-loft h-halina s-insulating', "The low side is useless for standing but exactly right for lying down. Drawers underneath.");
idea('i-stairlight', 'Put a light on every second loft step', 'plan', '07-24', 'p-loft h-halina', "Small ones at ankle height. Mum gets up twice a night and will not switch on the big lamp.");
idea('i-talkpace', 'If I can tell a story, the pace is right', 'insight', '06-21', 'p-race a-health', "Simpler than a watch. Tuulikki tests me by asking what I read this week.");
idea('i-dialect', "Leave Grandma's spelling exactly as she says it", 'insight', '03-01', 'p-book h-wanda s-kitchens', "The moment I tidy a sentence it stops sounding like her kitchen.");
idea('i-sunday', 'Why do hard talks go better while walking?', 'question', '08-15', 'h-teo a-family', "We settled the loft on the coast path in twenty minutes after three weeks at the table.");

// ---------------------------------------------------------------- playbooks
const playbook = of('playbook');
playbook('b-firing', 'Fire the oven for a morning bake', 'in use', '11-12', 'p-bakery h-rui c-smallfires', "Light at eight the evening before, close the door at eleven, sweep at four and wait until the back wall reads 250. Never skip the damp cloth test on the floor bricks.", { e: '12-21' });
playbook('b-testbake', 'Write up a test bake', 'in use', '02-04', 'p-bakery a-learning', "Weigh, photograph the cut face, write one line on taste and one on what to change. Change only one thing next time.", { e: '12-10' });
playbook('b-books', 'Close the month with Anneke', 'in use', '07-07', 'a-money h-anneke', "Photograph every receipt, match the shop account line by line, move the tax share, then send her the sheet by the fifth.");
playbook('b-rib', 'Steam and fit a rib', 'in use', '07-05', 'p-boat s-steam e-ribs', "Forty minutes in the tube, gloves on, bend past the shape, clamp in the middle first. One person holds the watch and nothing else.");
playbook('b-tidal', 'Work out a tidal height without panic', 'in use', '10-09', 'p-course h-ravindra s-tides', "Write down high, low and range before touching the curve. Then draw it, read it, and say the answer aloud with the unit.", { e: '12-08' });

// ---------------------------------------------------------------- goals, values, aspirations
const goal = of('goal');
goal('g-open', 'Open the shop five mornings a week', 'active', '02-22', 'v-craft v-neighbours', "I will know it is real when the door has been open on time for twenty mornings in a row.", { deadline: '2027-03-31', e: '12-08' });
goal('g-loan', 'Pay back the fit-out loan in four years, not five', 'active', '06-15', 'a-money o-union v-honesty', "It means an extra 75 a month. If the first winter is thin, the ordinary plan is good enough.", { deadline: '2030-06-15' });
goal('g-launch', 'Sail Tansy round Fallow Island with the children', 'active', '01-05', 'v-family v-outdoors h-ines h-bram', "One summer day, a picnic, and nobody seasick on the way home.", { deadline: '2027-08-31' });
goal('g-skipper', 'Read any local chart without help', 'active', '08-24', 'v-curiosity', "The test is planning a full day trip and having Ravindra find nothing to circle.", { deadline: '2027-03-18' });
goal('g-orchard', 'Twelve trees standing after two winters', 'active', '02-01', 'v-neighbours o-garden', "Planting is the easy part. Two winters of salt wind will say whether we chose well.", { deadline: '2028-03-31' });
goal('g-loft', 'Mum can stay a whole month in comfort', 'idea', '04-06', 'v-family h-halina', "A door that closes, a safe stair and a lamp she can reach from bed.", { deadline: '2027-10-31' });
goal('g-half', 'Finish a half marathon healthy', 'achieved', '03-02', 'v-outdoors a-health', "Finished, slept well, and walked down the stairs normally the next day.", { deadline: '09-20', e: '09-21' });
goal('g-recipes', "Thirty of Grandma's recipes on paper by June", 'achieved', '01-11', 'v-family h-wanda', "Thirty-one in the end, because Kazik found the plum soup.", { deadline: '06-13', e: '06-13' });
goal('g-ovendays', 'Six oven days in the first summer', 'idea', '11-16', 'v-neighbours', "Six is enough to learn whether people want it or only like the idea.", { deadline: '2027-10-15' });

const value = of('value');
value('v-family', 'Family at the table', 'held', '01-03', 'a-family', "If a plan regularly removes me from dinner, the plan is wrong. Bake nights are the agreed exception, twice a week.");
value('v-craft', 'Work done properly', 'held', '01-03', 'a-learning', "Do it so that the next person who opens it up is not annoyed with me. Often the next person is me.");
value('v-honesty', 'Say the number out loud', 'held', '01-03', 'a-money', "Costs, times and mistakes get said while they are still small. I grew up with whispers about money and do not want that here.");
value('v-neighbours', 'Be useful to the street', 'held', '01-03', 'a-town', "I want to be someone people can borrow a ladder from, and who asks to borrow one back.");
value('v-outdoors', 'An hour outside every day', 'held', '01-03', 'a-health', "Weather included. I have rarely come home in a worse mood than I left.");
value('v-curiosity', 'Keep learning something hard', 'held', '01-03', 'a-learning', "I like being a beginner somewhere. It keeps me patient with the people I teach.");

const aspiration = of('aspiration');
aspiration('w-steady', 'Be a steady person to work beside', 'held', '01-03', 'v-craft h-folasade h-greta', "Same voice at four in the morning as at ten. Say what I need before I am annoyed about it.", { e: '12-10' });
aspiration('w-present', 'Be there when I am there', 'held', '01-03', 'v-family h-ines h-bram', "Phone in the drawer from dinner until bedtime. The children notice within a minute when it is not.");
aspiration('w-finish', 'Finish what I start, or say that I will not', 'held', '02-28', 'v-honesty n-lasttenth', "Fewer half-done things in the hallway. Dropping something on purpose counts as finishing it.");
aspiration('w-host', 'Make strangers feel expected', 'held', '06-07', 'v-neighbours p-bakery', "A chair pulled out, a name remembered, water without asking.");
aspiration('w-elder', "Know my grandmother's stories well enough to tell", 'held', '01-25', 'h-wanda v-family p-book', "Not only the recipes. Who sat where, who was not speaking to whom, and why the plates do not match.");

// ---------------------------------------------------------------- patterns and portraits: guesses with evidence, open to challenge
const pattern = of('pattern');
pattern('n-lasttenth', 'The last tenth of a job waits the longest', 'named', '05-24', 'j-0524 j-0906 j-1206 p-boat', "Shelves without their final screws, a hull with one unpainted strip. Three diary pages in seven months mention it.", { confidence: .75, e: '12-06' });
pattern('n-walks', 'I settle hard questions outdoors', 'hypothesis', '08-16', 'j-0815 i-sunday k-loft', "The loft, the loan and the race were all settled on foot. I have no example from a desk this year.", { confidence: .6 });
pattern('n-sleep', 'Short sleep comes before a sharp answer', 'named', '06-28', 'j-0627 j-1101 f-snapped a-health', "On four of the five days when I noted snapping at someone, I had slept under five hours.", { confidence: .8, e: '12-12' });
pattern('n-lists', 'I write longer lists when I am worried', 'hypothesis', '10-04', 'j-1003 f-inspection j-1216', "Lists of over twenty lines appear only in the weeks before an inspection or a payment.", { confidence: .5, e: '12-17' });

const portrait = of('portrait');
portrait('q-builder', 'You act as someone who learns by repairing', 'standing', '08-30', 'p-boat e-ribs x-rivet i-quiet', "Based on the boat, the wardrobe proving box and the rewired lamp. I agree with this one.", { confidence: .7 });
portrait('q-host', 'You act as someone who feeds people first', 'proposed', '12-13', 'e-neighbours x-bread h-noor w-host', "Eleven notes this year mention bread given away before anything was asked for. I have not answered yet.", { confidence: .65, e: '12-11' });
portrait('q-lone', 'You act as someone who prefers to work alone', 'vetoed', '09-27', 'p-race h-tuulikki x-rivet', "I rejected this. The notes show quiet company, which is not the same as wanting nobody there.", { confidence: .4, vetoed: true, e: '09-29' });

// ---------------------------------------------------------------- opportunities (status = stage)
const chance = (id, title, provider, stage, date, deadline, links, text, e) => put('opportunity', id, title, stage, date, links, text, { provider, deadline, stage, e });
chance('u-hearth', 'Small Hearths grant for shared kitchens', 'Tidewater Neighbours Fund', 'preparing', '11-20', '2027-01-29', 'p-ovendays a-town', "Up to 4,000 for places where people cook together. They want two letters from neighbours and a simple budget.", '12-08');
chance('u-shopfront', 'Shopfront repair grant for old buildings', 'Port Elsin Town Council', 'submitted', '08-05', '10-15', 'p-bakery o-council h-tamsin', "Covers half the cost of the window frames. Tamsin signed as owner and the answer is due in January.");
chance('u-woodboat', 'Wooden Boat Winter Bursary', 'Lantern Head Heritage Trust', 'accepted', '02-10', '03-31', 'p-boat a-learning', "Paid for the larch and the copper rivets. In return I show the finished hull to a school group.", '04-24');
chance('u-treeweek', 'Free hedging plants for community gardens', 'Greenshore Tree Circle', 'accepted', '09-12', '10-20', 'p-garden o-garden h-paloma', "Sixty hawthorn whips for the windy side. They came in a sack that looked like a bundle of sticks.", '11-14');
chance('u-energy', 'Low-cost loan for shop heat recovery', 'Elsin Sound Credit Union', 'closed', '06-15', '07-31', 'p-bakery a-money o-union', "Would have captured heat from the flue for hot water. Only open to shops that have traded for a year.");
chance('u-millday', 'Two-day stoneground flour programme', 'Tullivar Mill', 'shortlisted', '12-07', '2027-02-26', 'a-learning o-mill h-eamon', "Two days in March at the mill, eight places, mostly for bakers. Folasade could hold the shop for one of them.");

// ---------------------------------------------------------------- roles and rules
const role = of('role');
role('r-archivist', 'Archivist', 'active', '01-04', 'z-delete a-home', "Files new notes, fixes links and suggests where a scrap belongs. May create and link notes; may not delete anything or change my words.", { e: '12-06' });
role('r-researcher', 'Researcher', 'active', '01-04', 'z-sources a-learning', "Reads what I point to and writes short summaries with the source attached. May add sources and claims; may not mark a claim as fact.");
role('r-planner', 'Planner', 'active', '01-04', 'z-evening p-bakery', "Orders the week around bakes, ferry shifts and school. May move due dates that I set myself; may not promise my time to anyone.", { e: '12-11' });
role('r-coach', 'Coach', 'active', '03-02', 'a-health w-present', "Asks what I meant to do and what I did. May ask one question a day; may not turn my feelings into scores.");
role('r-critic', 'Critic', 'active', '02-22', 'w-finish c-overnight', "Looks for the weakest part of a plan and says it plainly. May attach a counterargument; may not edit the plan itself.");
role('r-guardian', 'Guardian', 'active', '01-04', 'z-send z-children', "Checks every outgoing message and every change against my rules. May stop an action and ask me; may not approve anything in my place.");
const rule = of('rule');
rule('z-send', 'Nothing is sent without my yes', 'in force', '01-04', 'v-honesty', "Drafts are welcome at any hour. Sending, booking and paying wait until I have read the exact text.");
rule('z-delete', 'Archive, never delete', 'in force', '01-04', 'v-honesty', "If something looks useless, move it aside and tell me. I have been wrong about useless before.");
rule('z-children', 'Nothing about the children leaves the vault', 'in force', '01-04', 'h-ines h-bram a-family', "No names, no photos, no school details, not even in a summary for someone we trust.");
rule('z-sources', 'Say where a fact came from', 'in force', '01-04', 'v-curiosity', "A claim about a person or a price needs a date and a source beside it. If there is none, write that there is none.");
rule('z-evening', 'No work prompts after eight in the evening', 'in force', '03-28', 'v-family w-present', "Only a fire, a leak or a call from family may break this. Everything else can wait for the morning list.", { e: '10-04' });

// ---------------------------------------------------------------- inbox: raw scraps, not sorted yet
const parcel = (id, title, date, links, text) => put('parcel', id, title, 'new', date, links, text);
parcel('m-hinge', 'hinge for the hatch, brass??', '12-22', 'p-boat', "80 mm maybe 90, ask M if the old one can be saved");
parcel('m-voice', 'voice note from the walk home', '12-21', 'p-bakery', "opening song? no. bell on the door though. the old one from the chandlery is in a box somewhere");
parcel('m-plum', 'plum soup, 2 kinds', '12-20', 'h-wanda', "grandma says kazik wrote down the wrong one. the other has cloves and no cream");
parcel('m-receipt', 'photo of receipt, lime putty', '12-19', 'a-money', "38.50, paid cash, not sure which account");
parcel('m-number', 'number on a bun bag', '12-18', '', "ends in 417, says 'call re chairs', not my handwriting");
parcel('m-quote', 'thing R said on Thursday', '12-17', 'h-ravindra', "'the chart is a letter from someone who was careful' or close to that");
parcel('m-bram', 'bram question of the day', '12-16', 'h-bram', "does the bread know it is getting bigger");
parcel('m-gift', 'folasade present', '12-15', 'h-folasade', "green scarf? tickets for the choir thing. NOT walnuts");
parcel('m-gate', 'garden gate width', '12-13', 'p-ovendays', "1.12 at the bottom, 1.09 at the top, trailer is probably wider");

// ---------------------------------------------------------------- events
const event = (id, title, date, place, links, text, e) => put('event', id, title, 'happened', date, links, text, { place, e });
event('e-survey', "Lorcan surveys Tansy's hull", '01-17', 'Treskillick Boatyard', 'p-boat s-survey h-morwenna', "Three hours with a small hammer and a torch. He marked the soft planks in chalk and the chalk is still there.");
event('e-viewing', 'First look inside the old chandlery', '02-21', '4 Net Loft Lane', 'p-bakery h-tamsin h-teo', "Tamsin had to shoulder the door open. It smelled of tar and rope, and the light at the back was better than we had dared to hope.");
event('e-grafting', 'Grafting afternoon at the garden', '03-14', 'Rope Walk Community Garden', 'p-garden h-paloma h-siobhan h-ines s-grafting', "Fourteen people, ten grafts of ours and two plasters. Ines tied every one of the knots.");
event('e-keys', 'We get the keys to Net Loft Lane', '03-27', '4 Net Loft Lane', 'p-bakery h-tamsin h-folasade h-teo', "Two keys on a loop of tarred string. Folasade swept the floor before anyone took a photo.");
event('e-demolition', 'Old counter and false ceiling come out', '04-18', '4 Net Loft Lane', 'p-bakery h-teo h-kazik h-noor', "Eleven people, one skip and a box of brass cleats behind the wall. The ceiling was hiding forty centimetres of height.");
event('e-birthday', "Grandma's 85th birthday", '06-13', 'Village hall inland', 'p-book h-wanda h-halina h-kazik h-teo', "Forty-three guests and forty recipe books on a table by the door. She signed them all and refused to use her glasses.");
event('e-ribs', 'Rib steaming weekend', '07-04', 'Treskillick Boatyard', 'p-boat h-morwenna h-teo s-steam', "Twelve ribs in two days, eleven of them good. Teo held the stopwatch and I held the hot end.");
event('e-openday', 'Open day at the Rope Walk', '07-19', 'Rope Walk Community Garden', 'p-garden h-paloma h-ines h-cuthbert', "About two hundred visitors. Ines sold every seedling and kept accounts on her arm.");
event('e-fallow', 'Family day on Fallow Island', '08-09', 'Fallow Island', 'h-teo h-ines h-bram a-family', "Rode over on Teo's own ferry. We looked for the channel Tansy would take and ate everything before eleven.");
event('e-firstclass', 'First evening of the navigation course', '09-10', 'Strandgate Evening College', 'p-course h-ravindra o-college', "Sixteen people and nine pairs of dividers. We found our own street on the chart and then the rock we never knew was there.");
event('e-half', 'The Lantern Head half', '09-20', 'Lantern Head', 'p-race h-tuulikki o-runners h-teo', "Headwind out, tailwind home, 2:04:31. Bram held up a sign with a crab on it at the last bend.");
event('e-dome', 'Rui closes the oven dome', '10-10', '4 Net Loft Lane', 'p-bakery h-rui h-folasade h-ines', "The last brick came from his grandfather's oven. Nobody spoke until he took the wooden form away.");
event('e-shed', 'Tansy moves into the small shed', '10-24', 'Treskillick Boatyard', 'p-boat h-morwenna h-teo h-haruto', "Six people and four rollers. She fits with a hand's width to spare on each side.");
event('e-firstfire', 'First small fire in the oven', '10-31', '4 Net Loft Lane', 'p-bakery h-rui h-folasade h-ines h-bram', "A fire the size of a shoebox. The children said goodnight to the oven and Ines called it Auntie.");
event('e-trees', 'Seven trees go into the corner', '11-14', 'Rope Walk Community Garden', 'p-garden h-paloma h-cuthbert h-siobhan', "Cold, dry and still, which Paloma says happens once a year. Each tree has a slate with a name on it.");
event('e-neighbours', 'First test bake for the neighbours', '11-28', '4 Net Loft Lane', 'p-bakery h-noor h-greta h-folasade h-abiola', "Sixty-two loaves gone by half past ten. I burned the rolls, and people ate those as well.");
event('e-lanterns', 'Lantern walk along the quay', '12-12', 'Port Elsin quay', 'h-ines h-bram h-noor a-town h-siobhan', "Every child in town with a paper boat on a stick. Ours had a gaff rig, of course.");
event('e-signoff', 'Electrical sign-off at the shop', '12-18', '4 Net Loft Lane', 'p-bakery h-pradeep', "Pradeep tested all fourteen circuits and gave me the certificate in a plastic sleeve. One fewer paper on the wall list.");

// ---------------------------------------------------------------- diary
const day = (date, title, energy, links, text, status = 'entry') => put('journal', 'j-' + date.replace('-', ''), title, status, date, links, text, energy ? { energy } : {});
day('01-03', 'A list for the year on the back of a chart', 4, 'p-boat a-family h-teo', "Wrote down what I want from this year: bread, a boat that floats, and more dinners. Teo added sleep in capital letters.");
day('01-12', 'Frost inside the tarpaulin', 3, 'p-boat h-morwenna', "Scraped old paint off Tansy for two hours before my fingers gave up. The wood under it is the colour of tea.");
day('01-24', 'Muddy boots and a very good kettle', 4, 'o-garden h-paloma p-garden', "First Saturday at the Rope Walk. Paloma showed me the corner where nothing grows and said, that one is yours.");
day('01-30', 'The pipe above the bath', 1, 'a-home h-noor h-teo', "Water through the ceiling at two in the morning. Noor took the children in their pyjamas and we stood in the bath with a bucket and a spanner.");
day('02-08', 'Ines ties a bowline behind her back', 4, 'h-ines a-family', "Rain all day, so we did knots at the kitchen table. She is faster than I am and knows it.");
day('02-21', 'I have seen the room', 5, 'p-bakery e-viewing h-folasade', "I walked home the long way so that I could think about it alone for a bit. Then I rang Folasade and talked for an hour.");
day('02-27', 'Last shift at the hotel', 3, 'a-learning h-folasade', "Handed back my apron and kept the scraper. The night porter gave me a loaf tin with a dent in it.");
day('03-07', 'An hour alone with a riveting hammer', 4, 'p-boat h-morwenna i-quiet', "The first eight rivets are ugly and the ninth is not. Morwenna looked at them for a while and said, carry on.");
day('03-18', 'Counting people from a doorstep', 3, 'p-bakery h-teo', "Sat on the step of the chandlery with a flask and made marks in a notebook. Forty-one people before ten, and six of them said hello.");
day('03-28', 'First coffee on our own floor', 5, 'p-bakery h-teo h-folasade', "We sat on upturned crates with the door open. It is cold, dirty and ours for ten years.");
day('04-06', 'Mum on the loft ladder', 3, 'p-loft h-halina', "She climbed up to see the view and needed ten minutes to come down. Neither of us mentioned it at dinner.");
day('04-19', 'Dust in my ears', 2, 'p-bakery e-demolition h-kazik', "Everything hurts in a satisfying way. Kazik found a chandler's price list from 1961 and has framed it already.");
day('04-27', 'A slow run in new leaves', 4, 'a-health h-tuulikki p-race', "Seven kilometres and we talked about her mother the whole way. I did not look at my watch once.");
day('05-03', 'Reading about motors in bed', 3, 'p-boat s-motors', "Seven small motors compared in one long table. I like the quiet ones and I do not like the numbers beside them.");
day('05-14', "Rui's cracked brick", 4, 'p-bakery h-rui s-heat', "He passed it round the shed like a relic. I have put 'do not hurry the fire' at the top of the oven page.");
day('05-24', 'Four screws', 2, 'a-home h-teo', "The hallway shelf has been waiting for its last four screws since March. It took six minutes.");
day('06-07', 'Strangers at the long table', 5, 'a-town h-noor w-host', "Noor invited her night shift, I made too much soup, and by nine nobody could tell who knew whom.");
day('06-13', 'Forty books by the door', 5, 'p-book e-birthday h-wanda', "Grandma read the first page aloud and stopped at the word stubborn. Then she laughed, and so did the whole hall.");
day('06-27', 'Four hours of sleep, and it showed', 1, 'a-health h-teo p-bakery', "The drain quote arrived at midnight and I read it at midnight. Was short with Teo over a spoon.");
day('07-05', 'Eleven good ribs', 5, 'p-boat e-ribs h-teo', "Burnt thumb, wet shoes, enormous pasta. The boat has a shape again when you look along her.");
day('07-12', 'Fourteen kilometres before breakfast', 4, 'p-race h-tuulikki', "Longest run so far. The lighthouse was in fog, so we turned round where we thought it was.");
day('07-19', 'Soil under everybody\'s nails', 4, 'p-garden e-openday h-ines', "Stood behind the tea urn for five hours. Cuthbert explained the queen bee to a man who had only asked for the toilet.");
day('08-02', 'Eleven notebooks on a kitchen table', 4, 'h-oskar p-boat i-oldlog', "Oskar opened the log for 1983 and read me one day of it. Wind, course, what they ate, who was sick.");
day('08-15', 'We settle the loft on the coast path', 3, 'p-loft h-teo k-loft', "Three weeks of circling it at the table and twenty minutes on the path. The loft waits, and Mum already knows why.");
day('08-23', 'After the storm', 2, 'p-garden h-paloma o-garden', "Two beds gone and the shed door in the neighbour's plot. We dug, and people I had never met brought rakes.");
day('08-30', 'What the summer went into', 3, 'p-bakery p-boat p-race', "Reading back June to August: the shop got the hours, the boat got the weekends, the running got what was left. It was a fair split, though I missed swimming.", 'reflection');
day('09-06', 'One strip of paint short', 3, 'p-boat h-teo', "The whole starboard side is primed except one strip, because I ran out of light and then out of interest. It will still be there on Saturday.");
day('09-10', 'Back in a classroom', 4, 'p-course e-firstclass h-ravindra', "New pencil, new notebook, the oldest feeling in the world. Ravindra wrote DEPTH on the board and underlined it twice.");
day('09-20', 'Two hours, four minutes, thirty-one seconds', 5, 'p-race e-half h-tuulikki', "I cried a little at the turn and blamed the wind. Tuulikki had liquorice in her sleeve for the last hill.");
day('10-03', 'Twenty-six lines on the list', 2, 'p-bakery p-loft f-inspection', "Wrote the list twice to see if it got shorter. Crossed out the loft for this year, which helped more than the coffee did.");
day('10-10', 'A brick from another oven', 5, 'p-bakery e-dome h-rui', "I keep going back to the shop to look at it. It is only a dome of brick and I have never owned anything that felt so old.");
day('10-25', 'Tansy indoors at last', 4, 'p-boat e-shed h-morwenna', "It is strange to see her under a roof. I stayed for an hour after the others had left and just swept.");
day('11-01', 'A short night and a sharp morning', 2, 'h-bram e-firstfire a-health', "Got up twice to check the oven. Told Bram to hurry in a voice I did not like, and said sorry on the way to school.");
day('11-14', 'Seven slates with names', 4, 'p-garden e-trees h-siobhan', "Mine is the third from the gate, an apple nobody has a proper name for. The children watered it so well that it stood in a pond.");
day('11-28', 'Sixty-two loaves and no rolls', 5, 'p-bakery e-neighbours h-greta', "The queue reached the net racks. Greta kept it moving while I opened every window to let the smoke out.");
day('12-06', 'The strip is still there', 3, 'p-boat h-morwenna n-lasttenth', "Three months later I found the unpainted strip from September. Did it before taking my coat off.");
day('12-12', 'Paper boats after dark', 4, 'e-lanterns h-ines h-bram', "Bram's lantern went out four times and four different people lit it again. Slept nine hours.");
day('12-16', 'Counting backwards from February', 3, 'p-bakery h-dilnoza y-opening', "Fifty-nine days. Wrote every remaining visit and delivery on one sheet, and it does fit, with three weeks to spare if nobody gets ill.");
day('12-19', 'Two tins, six tasters', 4, 'p-bakery x-blind h-folasade c-sameday', "Nobody could tell the short proof from the long one. Folasade enjoyed that more than she should have.");
day('12-21', 'Shortest day, longest bake', 3, 'p-bakery h-folasade h-halina', "Forty loaves for the holiday orders, out by seven. Walked home as it got light and slept until the coffee was already cold.");

// ---------------------------------------------------------------- conversations (status = how we spoke)
const talk = (id, title, medium, date, links, text, e) => put('conversation', id, title, medium, date, links, text, { e });
talk('k-oskar', 'Oskar tells me about the buoy', 'in person', '05-10', 'h-oskar p-boat', "The patch by the mast is from 1994, when he was looking at a seal and not at the buoy. He asked me not to sand it away.");
talk('k-folasade', 'Folasade says yes in the car park', 'in person', '01-19', 'h-folasade p-bakery', "I had prepared a page of arguments and she needed none of them. Her one condition is that we both have a key and a vote.");
talk('k-wanda', 'Grandma on where the flour bin stood', 'in person', '02-15', 'h-wanda h-halina p-book s-interview', "By the stove, so the cat slept on it. From there she remembered nine recipes in an hour.");
talk('k-tamsin', 'Tamsin on rent and the rope drum', 'in person', '03-11', 'h-tamsin p-bakery', "Ten years, with a break at five for either side. She does not want a deposit, she wants the drum looked after.");
talk('k-union', 'Anneke goes through the loan line by line', 'video', '05-28', 'h-anneke o-union p-bakery a-money', "She read every line aloud and stopped at three of them. We asked for the first payment to move to September and they agreed.");
talk('k-eamon', 'Eamon on why rye is not wheat', 'call', '03-19', 'h-eamon o-mill p-bakery', "Order it coarse and use it within three weeks. He will hold a sack for us if the river is low.");
talk('k-dilnoza', 'Dilnoza walks the empty shop', 'in person', '05-13', 'h-dilnoza p-bakery s-fitout', "She paced out the distance from basin to bench and wrote on the wall with chalk. Better now than after tiling.");
talk('k-rui', 'How long an oven has to dry', 'in person', '10-10', 'h-rui p-bakery c-smallfires', "Three weeks of patience, then twelve small fires. If I see steam from the outside bricks I am to stop and go home.");
talk('k-loft', 'Teo and I agree to wait with the loft', 'in person', '08-15', 'h-teo p-loft d-loft', "He was relieved, and so was I. We will tell Mum together and give her a month, not just a year.");
talk('k-mum', 'Telling Mum the loft has to wait', 'call', '08-16', 'h-halina p-loft', "She said she had guessed, and that she likes our sofa. Then she asked whether the stair could turn left.");
talk('k-paloma', 'Paloma on small trees and big wind', 'in person', '02-14', 'h-paloma p-garden d-rootstock', "She showed me the leaning pear outside the chapel as a warning. Stakes for three years and no argument.");
talk('k-siobhan', 'Siobhan lends me her question list', 'chat', '02-03', 'h-siobhan p-book', "Twenty-one questions, and none of them is about food. She says the food always comes by itself.");
talk('k-haruto', 'Haruto unfolds the old mainsail', 'in person', '05-30', 'h-haruto p-boat', "We laid it out on the loft floor in our socks. The cloth is good, the stitching is tired, and one patch is made from a flour sack.");
talk('k-pradeep', 'Pradeep and the old fuse board', 'in person', '06-02', 'h-pradeep p-bakery', "He took one photo, sent it to his brother and laughed. Full rewire, two weeks, price in writing by Friday.");
talk('k-mahlet', 'Tasting nine coffees with rye', 'in person', '09-02', 'h-mahlet h-folasade p-bakery o-roast', "The light roast won with rye and lost with cardamom. Mahlet will make a blend that can stand next to both.");
talk('k-tuulikki', 'Tuulikki on running after nights', 'in person', '05-31', 'h-tuulikki p-race', "Broken toe, six weeks off, and she was funnier about it than I would be. I promised to keep her pace until she is back.");
talk('k-ravindra', 'Ravindra explains my wrong answer', 'in person', '10-15', 'h-ravindra p-course s-skerry', "He asked for the depth and I gave him the height. We did it again with a finger on the chart, and I have not mixed them up since.");
talk('k-bettina', 'Bettina on berth fourteen', 'call', '06-30', 'h-bettina p-boat o-harbour', "The owner of fourteen is moving his boat inland. If Tansy floats by June we are first on the list.");
talk('k-cuthbert', 'Cuthbert and the bad-tempered hive', 'in person', '05-23', 'h-cuthbert p-garden', "He wants the plum near the hives because it flowers first. The bad-tempered hive makes the best honey, he says, and he looked pleased about it.");
talk('k-kazik', 'Kazik offers to drive Grandma', 'call', '12-13', 'h-kazik h-wanda p-bakery', "Four hours each way with one stop for soup. He wants a job for the day, so he is on coats.");
talk('k-greta', 'First talk with Greta', 'in person', '10-22', 'h-greta h-folasade p-bakery', "She asked what we do with bread that does not sell and who decides the music. We showed her the oven and she asked to see the drain.");
talk('k-yusra', 'Yusra measures the window', 'in person', '07-29', 'h-yusra p-bakery', "She stood across the lane for ten minutes before taking out a ruler. The name should follow the curve and sit lower than I thought.");
talk('k-morwenna', 'Morwenna on canvas and plywood', 'in person', '12-05', 'h-morwenna p-boat d-deck', "Canvas breathes and plywood lasts. She would use canvas on her own boat, and told me to remember that she owns a boatyard.");
talk('k-dilnoza2', 'Dilnoza books the final visit', 'email', '12-18', 'h-dilnoza p-bakery o-council', "21 January at nine. She wants the cooling chart, the water temperature log and the cleaning rota on the table.");
talk('k-paloma2', 'Paloma on the date for the last trees', 'in person', '12-19', 'h-paloma p-garden p-ovendays', "The nursery van comes on 9 February. We also paced out a spot for an oven beside the shed, and the gate is the problem.");
talk('k-halina', 'Mum packs the big pot', 'call', '12-20', 'h-halina a-family', "Coach at ten, here by half past one on the 23rd. She is bringing the pot because she does not trust ours, and she is right.");

// ---------------------------------------------------------------- actions: things I did
const did = (id, title, date, links, text, e) => put('action', id, title, 'recorded', date, links, text, { e });
did('x-boat', 'Shook hands with Oskar over the last payment', '01-05', 'h-oskar p-boat', "Third and last payment for Tansy, with a rye loaf on top. He gave me the bronze lamp that belongs to her.");
did('x-rivet', 'Riveted the first new plank by myself', '04-11', 'p-boat h-morwenna d-planks', "Fifty-two copper rivets, six of them done twice. The seam is tight enough to stop a sheet of paper.");
did('x-recorder', 'Recorded four hours of Grandma cooking', '03-29', 'h-wanda p-book', "Two kitchens' worth of noise and one full recipe for rye with potato water. I cut nothing.");
did('x-objection', 'Wrote to the council about the flue height', '07-13', 'o-council h-sandoval p-bakery', "Attached Rui's sketch and three photos of the ridge. Teo read it first and took out the word obviously.");
did('x-loan', 'Signed the fit-out loan', '06-15', 'o-union h-anneke p-bakery g-loan', "18,000 over five years. I read the page about late payments twice and then signed with the bank's terrible pen.");
did('x-dig', 'Dug out two beds after the storm', '08-23', 'o-garden h-paloma p-garden', "Four hours with a borrowed spade. Saved the leeks and most of the beans.");
did('x-register', 'Signed up for the navigation evenings', '08-24', 'p-course o-college', "Paid in full so that I cannot talk myself out of it in November.");
did('x-sorry', 'Apologised to Bram on the way to school', '11-01', 'h-bram f-snapped', "He said it was fine and asked if ovens get lonely at night. I said that is why I go to check.");
did('x-photo', "Photographed Oskar's first two log books", '11-15', 'h-oskar i-oldlog p-boat', "One hundred and eighty-four pages, and coffee after every fifty. Nine notebooks left.");
did('x-bread', 'Left a warm loaf on nine doorsteps', '12-01', 'h-noor a-town p-bakery', "Test loaves from the Tuesday bake, with a note about the smoke. Four plates came back with something on them.");
did('x-bake9', 'Baked test batch nine, an overnight rye', '12-08', 'p-bakery s-rye h-tamsin', "Eight degrees for fourteen hours. Best crumb so far, though the base was pale, so the floor needs another twenty minutes.");
did('x-chartlight', 'Timed six harbour lights with Ines', '12-04', 'p-course h-ines i-lights', "Five of six matched the chart. The sixth was somebody's kitchen.");
did('x-count', 'Counted the shop float with Anneke', '12-16', 'a-money h-anneke p-bakery', "There is enough for eleven weeks without a single sale. She underlined eleven and we both felt better.");
did('x-blind', 'Ran a blind tasting of two tin loaves', '12-19', 'p-bakery h-folasade h-greta h-noor', "Six tasters, two plates, no labels. Two preferred the short proof, one the long, and three could not tell.");
did('x-stem', 'Paid Morwenna for the bronze stem fitting', '12-19', 'p-boat h-morwenna', "Second-hand from a boat broken up last year. It needs one hole filled and one drilled.");
did('x-order', 'Sent the January flour order to Eamon', '12-16', 'h-eamon o-mill p-bakery', "Six sacks of wheat, two of coarse rye, delivery on the 6th because the mill is closed until the 4th.");

// ---------------------------------------------------------------- feelings, written down as they came
const felt = (id, title, feeling, date, intensity, links, text) => put('arising', id, title, feeling, date, links, text, { intensity });
felt('f-room', 'Light at the back of the empty shop', 'joy', '02-21', 5, 'e-viewing p-bakery', "A lift in the chest when the back door opened and the sun came in. It stayed all the way home.");
felt('f-pipe', 'Water coming through the ceiling', 'worry', '01-30', 4, 'a-home', "Cold hands, very fast thoughts about money. It eased once the tap was shut.");
felt('f-ladder', 'Watching Mum come down the ladder', 'sadness', '04-06', 3, 'h-halina p-loft', "She held each rung for a moment. Something heavy behind the ribs that did not need fixing right then.");
felt('f-rivet', 'The sound of a good rivet', 'calm', '03-07', 3, 'p-boat h-morwenna', "Three taps, then a fourth that sounds closed. My shoulders came down without being told.");
felt('f-speech', "Grandma's hand on the book", 'joy', '06-13', 5, 'e-birthday h-wanda', "Warm face, wet eyes, no wish to be anywhere else.");
felt('f-drain', 'The drain quote at midnight', 'anger', '06-26', 4, 'p-bakery a-money', "Heat in the neck at the second page. It was the price and also the hour.");
felt('f-spoon', 'After the quarrel about a spoon', 'sadness', '06-27', 2, 'h-teo a-family', "A flat feeling in the kitchen when the door closed. It lifted when he came back with the wrong milk.");
felt('f-yes', 'The loan letter says yes', 'relief', '06-12', 4, 'o-union p-bakery', "Read it standing up, then sat down on the stairs. A long breath out.");
felt('f-storm', 'The garden after the storm', 'sadness', '08-22', 3, 'p-garden o-garden', "Looked at the flat beans and did not want to talk. Others stood there quietly too.");
felt('f-path', 'Walking home after the loft talk', 'relief', '08-15', 3, 'h-teo p-loft', "Lighter with each gate we went through. I noticed I was hungry again.");
felt('f-turn', 'At the lighthouse turn', 'joy', '09-20', 5, 'e-half p-race', "The wind went behind me and everything opened up. Laughing and crying at the same time.");
felt('f-inspection', 'Sunday night before the council visit', 'worry', '09-13', 4, 'p-bakery h-dilnoza', "Tight stomach, a wish to write another list. The kitchen clock was very loud.");
felt('f-form', 'Same form, third time', 'anger', '07-10', 3, 'o-council p-bakery', "Jaw clenched over a box I had already filled in twice. It passed on the walk to the post box.");
felt('f-sweep', 'Sweeping the shed after everyone left', 'calm', '10-24', 2, 'p-boat e-shed', "Broom, dust, one lamp. Nothing was asked of me for an hour.");
felt('f-snapped', 'The voice I used with Bram', 'sadness', '11-01', 3, 'h-bram a-family', "A sinking feeling at the gate when he went quiet. It softened after we had talked.");
felt('f-smoke', 'Smoke and a queue at the same time', 'worry', '11-28', 3, 'e-neighbours p-bakery', "Quick pulse, dry mouth, eyes on the door. By the tenth loaf it had turned into something closer to fun.");
felt('f-breaker', 'Every breaker has a label', 'relief', '12-18', 4, 'e-signoff h-pradeep', "Stood in front of the panel and read all fourteen. My hands were warm for the first time that day.");
felt('f-dark', 'Walking home at first light', 'calm', '12-21', 3, 'p-bakery a-health', "Empty lane, flour on my sleeves, gulls just starting. Nowhere to hurry to.");
felt('f-oskar', 'Oskar looking at the photos of Tansy', 'joy', '11-15', 4, 'h-oskar p-boat', "He held one photo for a long time and named the plank. I felt proud and a little shy.");
felt('f-empty', 'No bookings answered before the holidays', 'worry', '12-17', 2, 'p-bakery', "A small hum in the background all afternoon about the chairs. Quieter after writing it here.");

// ---------------------------------------------------------------- tasks. dates = 'completed due' for done, 'due' for todo and doing, the day it was dropped for dropped
let nTask = 0;
const task = (base, status) => (date, dates, title, links, text, x = {}) => {
  const [a, b] = dates.split(' ');
  const when = status === 'done' ? { completedOn: a, due: b } : status === 'dropped' ? { e: a } : { due: a };
  put('task', 't-' + String(++nTask).padStart(3, '0'), title, status, date, (base + ' ' + links).trim(), text, { ...when, ...x });
};
let done = task('p-bakery', 'done'), todo = task('p-bakery', 'todo'), doing = task('p-bakery', 'doing'), dropped = task('p-bakery', 'dropped');

done('02-22', '02-24 02-25', 'Ask the council what a bakery needs on the lane', 'o-council', "Change of use, food premises form and a flue drawing. In that order.");
done('02-25', '03-02 03-04', 'Measure every wall of the chandlery', 'h-teo', "Nothing is square. The back wall is eleven centimetres longer than the front.");
done('03-02', '03-10 03-12', 'Open a separate account for the shop', 'o-union a-money', "Two signatures for anything over 500.");
done('03-04', '03-20 03-20', 'Write the first five-year budget', 'h-anneke a-money', "Version four is the one Anneke stopped laughing at.");
done('03-12', '03-26 03-27', 'Get the lease read by somebody patient', 'h-tamsin h-anneke', "One clause about roof repairs was rewritten.");
done('03-28', '04-10 04-15', 'Hand in the change of use form', 'o-council', "Handed over at the counter at five past nine, stamped at ten past.");
done('03-28', '04-17 04-17', 'Book a skip for the demolition weekend', 'e-demolition', "The big one. It was full by Saturday lunch.");
done('04-19', '05-04 05-01', 'Clean and count the brass cleats', 'h-ines', "Fifty-three. Thirty are straight enough to use as coat hooks.");
done('04-30', '05-12 05-15', 'Choose where the oven goes', 'h-rui h-folasade', "Back left corner, so the flue runs straight up beside the old chimney.");
done('05-06', '05-20 05-20', 'Pass the food hygiene test', 's-hygiene o-college', "Forty-eight out of fifty. I mixed up two cooling times.");
done('05-13', '06-05 06-10', 'Send the drainage sketch to the council', 'h-dilnoza o-council', "Redrawn with the basin five steps from the bench, as chalked on the wall.");
done('05-27', '06-20 06-30', 'Strip four coats of paint off the shelves', 'h-sione h-teo', "Pitch pine underneath. Sione wants to use every board for the counter.");
done('06-02', '07-03 07-10', 'Get three prices for the floor drain', 'h-tamsin', "The middle one, because he came when he said he would.");
done('06-15', '07-17 07-15', 'Lay the new floor drain', 'h-tamsin', "Two days late and perfectly level. Tamsin paid for half.");
done('06-24', '07-30 07-31', 'Lime plaster the back wall', 'h-kazik', "Kazik came for a weekend and stayed for four days.");
done('07-07', '07-09 07-10', 'Claim back the double deposit on the fridge', 'h-anneke a-money', "Two calls and one email. The money came back after nine days.");
done('07-13', '08-12 08-15', 'Get the flue height approved', 'h-sandoval o-council', "Approved at ninety centimetres above the ridge instead of a full metre.");
done('07-20', '08-14 08-20', 'Have the building rewired', 'h-pradeep', "Fourteen circuits. The spare one runs to the front window.");
done('07-29', '08-28 08-31', 'Tile behind the basins', 'h-teo', "Second-hand white tiles, with one blue one that Bram put in.");
done('08-19', '08-21 08-22', 'Redo the price sheet with labour first', 's-pricing h-anneke', "The rye went up, the tin loaf went down a little.");
done('08-26', '09-08 09-10', 'Buy a used twenty-litre mixer', 'h-dov', "From a school kitchen that closed. It hums in a low B flat, says Folasade.");
done('09-02', '09-25 09-30', 'Order the oven bricks and lime mortar', 'h-rui', "Nine hundred bricks. Rui rejected thirty-one of them by ear.");
done('09-14', '09-18 09-21', 'Fix the two points from the council visit', 'h-dilnoza', "A lid for the bin and a cover on the light over the bench.");
done('09-28', '10-10 10-10', 'Build the oven base and dome with Rui', 'h-rui e-dome', "Nine working days. I carried and he built.");
done('10-05', '10-24 10-31', 'Hire someone for weekend mornings', 'h-greta h-folasade', "Three trial shifts, all paid. Greta starts in February.");
done('10-14', '10-29 10-31', 'Agree the window lettering with Yusra', 'h-yusra', "Deep teal with a thin cream edge.");
done('10-31', '11-12 11-15', 'Burn twelve small drying fires', 'h-rui b-firing', "One each evening, a little larger every time. Two hairline cracks, both allowed.");
done('11-12', '11-27 11-27', 'Borrow forty chairs and plates for the test bake', 'h-noor', "Nineteen kinds of plate. Noor kept the list of what belongs to whom.");
done('11-29', '12-16 12-18', 'Send the January flour order', 'h-eamon o-mill', "Six wheat, two coarse rye, delivery on the 6th.");
done('12-01', '12-18 12-18', 'Get the electrical certificate', 'h-pradeep e-signoff', "In a plastic sleeve, pinned to the wall by the breaker panel.");
done('12-14', '12-21 12-21', 'Bake the forty holiday orders', 'h-folasade b-firing', "Out of the oven by seven, all collected by eleven.");

doing('11-28', '2027-01-10', 'Settle the opening menu at eight things', 'h-folasade c-shortmenu', "Seven are agreed. The eighth is between cardamom buns and a cheese scone.", { e: '12-12' });
doing('12-01', '2027-01-20', 'Keep the oven temperature log for thirty bakes', 'i-logbook b-firing', "Seventeen so far. The floor loses heat faster than the walls.", { e: '12-21' });
doing('12-02', '2027-01-08', 'Collect the year-end papers for Anneke', 'h-anneke a-money', "Receipts are in one box at last. August is still missing two.", { e: '12-11' });
doing('12-08', '2027-01-19', 'Write the cleaning rota Dilnoza asked for', 'h-dilnoza h-greta', "Daily and weekly are written. Monthly needs somebody willing to do the flue door.", { e: '12-09' });
doing('12-05', '2027-01-15', 'Find twelve chairs that nearly match', 'h-noor', "Seven from the old customs hall, all with the same squeak.", { e: '12-08' });

todo('12-15', '2027-01-12', 'Fit the counter top with Sione', 'h-sione', "Arrives on the 11th. It needs four people and an empty doorway.", { e: '12-06' });
todo('12-18', '2027-01-21', 'Final council visit at nine', 'h-dilnoza o-council', "Cooling chart, water log and rota on the table before she arrives.");
todo('12-10', '2027-01-25', 'Call Yusra when three dry days line up', 'h-yusra', "Above eight degrees, no wind from the east.");
todo('11-24', '2027-01-14', 'Book coffee training for Greta and me', 'h-mahlet h-greta o-roast', "Mahlet offered two mornings. Greta can only do it after her exams or on a Sunday.");
todo('11-24', '2027-01-18', 'Order the first ten kilos of Slack Tide', 'h-mahlet o-roast', "Ask for it to be roasted the week before, not the day before.");
todo('12-16', '2027-01-06', 'Be at the shop for the flour delivery', 'h-eamon', "Eight sacks. Keep the store room at 54 percent or below.");
todo('12-08', '2027-01-09', 'Replace the belt on the mixer', 'h-dov', "Dov wrote a number on the box. Ring it before the belt decides for us.");
todo('11-28', '12-20', 'Fix the rolls: lower shelf, shorter bake', 'e-neighbours', "They burned at the front edge. Try nine minutes and turn the tray.");
todo('12-01', '12-19', 'Give back the last four borrowed plates', 'h-noor', "Two blue, one with a fish, one with a chip that was there before.");
todo('12-02', '2027-02-01', 'Write to neighbours about delivery times', 'a-town h-abiola', "Say plainly that the van comes at six and that it will be quiet.");
todo('12-02', '2027-02-05', 'Plan the family bake before opening', 'h-tamsin h-wanda h-kazik', "One morning with everyone who carried something. Grandma gets the first loaf.");
todo('11-30', '2027-01-30', 'Buy a till that also works when the line is down', 'a-money h-anneke', "Must export a plain table. Anneke has seen too many pretty ones.");
todo('12-06', '2027-01-16', 'Hang thirty cleats as coat hooks', 'h-ines', "Ines has drawn the spacing on brown paper.");
todo('12-11', '2027-01-28', 'Pick a morning for the school visit', 'h-siobhan', "Twenty-two children, one hot oven. Two groups and a rope line.");
todo('12-12', '2027-02-08', 'Print the opening week hours for the door', 'h-yusra', "Thursday to Monday, seven until one. Large enough to read from a bicycle.");
todo('12-13', '2027-01-22', 'Test the smoke alarm with the oven lit', 'h-pradeep', "Tell Mr Abiola upstairs first.");
todo('12-19', '2027-01-13', 'Repeat the blind tasting with rye', 'h-folasade x-blind', "Same six people if they are willing, and cover the crusts this time.");

dropped('03-05', '04-22', 'Rent the yard behind the shop as well', 'h-tamsin', "Would have given us six outdoor seats and another wall to repair.", { reason: 'The rent for it equals a month of flour.' });
dropped('04-14', '07-16', 'Install heat recovery on the flue', 'u-energy', "Hot water for free after about nine years.", { reason: 'The loan is only for shops that have traded for a year.' });
dropped('05-20', '06-18', 'Make our own butter', 'h-folasade', "We tried it twice. It was lovely and took a whole morning.", { reason: 'No time for it and the dairy inland does it better.' });
dropped('06-19', '09-03', 'Build a website with online orders', '', "Drafted three pages and then nobody updated them.", { reason: 'A paper list by the till is enough for the first year.' });
dropped('07-29', '10-14', 'Paint the shopfront navy', 'h-yusra', "Two test patches on the frame.", { reason: 'Yusra showed me teal beside it and that was that.' });
dropped('09-30', '11-18', 'Open before the winter holidays', 'h-folasade', "We wanted the December customers.", { reason: 'The oven dried two weeks late and nobody wanted to rush the wiring.' });
dropped('10-26', '12-02', 'Serve soup from the first week', 'h-greta', "Three recipes tested, all good.", { reason: 'Needs a second sink, and eight things are enough to start.' });

// Tansy
[done, todo, doing, dropped] = ['done', 'todo', 'doing', 'dropped'].map(s => task('p-boat', s));
done('01-05', '01-17 01-20', 'Have the hull surveyed', 'e-survey s-survey', "Four planks, nine ribs, a good keel. Better than I feared.");
done('01-12', '02-14 02-15', 'Scrape the old paint off the port side', 'a-learning', "Five Saturdays. There were seven colours, and the oldest was green.");
done('02-12', '02-18 02-20', 'Ask Haruto to look at the mainsail', 'h-haruto', "He will patch it. The cloth is older than he is.");
done('02-20', '03-06 03-07', 'Pick larch boards from the yard stock', 'h-morwenna s-timber', "Four boards, three years dry, no knots near the edges.");
done('03-07', '03-28 03-31', 'Take off the four soft planks', 'h-morwenna', "One came away in my hands, the other three fought.");
done('03-28', '05-02 04-30', 'Fit the four new planks', 'd-planks x-rivet', "Two hundred and six rivets. The last board needed three tries at the steam box.");
done('05-10', '05-30 06-01', 'Lift out the old engine and tank', 'h-teo', "Teo borrowed a chain hoist from the ferry workshop. The bilge has never been this clean.");
done('05-24', '06-27 06-30', 'Cut twelve blanks for the new ribs', 'h-morwenna', "Nine from the survey, two more that Morwenna did not trust, one spare.");
done('07-05', '07-25 07-31', 'Rivet the new ribs in place', 'e-ribs h-teo', "Two people, one inside and one out, and a lot of shouting numbers.");
done('07-26', '08-20 08-20', 'Check the new planks after one summer', 'd-planks', "No movement worth measuring. The seams are even.");
done('09-05', '09-26 09-30', 'Caulk the port seams with cotton', 's-caulk', "It does go in with a sound. Took three evenings to hear it.");
done('09-28', '10-24 10-25', 'Move the boat into the small shed', 'e-shed h-haruto', "Four rollers, six people, no scratches.");
done('10-25', '11-28 11-30', 'Prime the inside of the hull', 's-slipway', "Two thin coats. Stopped at three every day because of the dew.");
done('09-06', '12-06 09-12', 'Paint the last strip on the starboard side', 'j-1206', "Eleven minutes of work, three months late.");
doing('11-22', '2027-01-31', 'Sand and varnish the thwarts', '', "The first coat stayed sticky for four days, so I took it off and started again.", { e: '12-10' });
doing('11-15', '2027-02-28', "Photograph the rest of Oskar's log books", 'h-oskar i-oldlog', "Two of eleven are done. He has marked the pages he wants me to read properly.", { e: '12-09' });
todo('12-05', '2027-01-15', 'Decide what covers the foredeck', 'd-deck h-morwenna', "Take the measurements first and stop asking everybody.");
todo('12-19', '2027-01-23', 'Fit the bronze stem fitting', 'h-morwenna x-stem', "Fill one hole, drill one, bed it in putty.");
todo('10-29', '2027-02-01', 'Book the slip for the launch in May', 'h-bettina o-harbour', "Bookings open that morning. The good tides go first.");
todo('11-19', '2027-01-30', 'Measure the boom for Haruto', 'h-haruto', "He has asked three times. To the centimetre, with the saddle on.");
todo('05-09', '2027-03-10', 'Order the electric motor and two batteries', 'd-motor s-motors', "Wait until the course covers tidal streams before settling the size.", { e: '12-06' });
todo('09-06', '2027-03-20', 'Cut the hatch where the fuel tank was', 'i-spare', "Find out about the hinge first.");
todo('11-15', '2027-03-31', 'Build a step so Oskar can get aboard', 'h-oskar', "Wide, with a rail on the left. His right shoulder is the bad one.");
todo('10-24', '2027-04-24', 'Clear and sweep the shed before we leave it', 'o-yard h-morwenna', "It is ours until the end of April. Leave it better than we found it.");
dropped('02-08', '05-09', 'Rebuild the old petrol engine', 'd-motor h-teo', "Teo got it to run for eleven minutes.", { reason: 'We chose a quiet motor instead.' });
dropped('06-30', '09-28', 'Get her afloat before winter', 'h-bettina', "It looked possible for about two weeks in July.", { reason: 'The shop needed September, and wet paint does not care about plans.' });

// Navigation course
[done, todo, doing, dropped] = ['done', 'todo', 'doing', 'dropped'].map(s => task('p-course', s));
done('08-24', '09-05 09-10', 'Buy dividers, a parallel rule and soft pencils', '', "The dividers are second-hand and open with one hand.");
done('09-10', '09-22 09-24', 'Learn the buoy shapes and colours', 'h-ines s-navcourse', "Ines made cards. We play for dried apricots.");
done('09-24', '10-01 10-01', 'Correct my chart for the moved buoys', 's-approaches', "Pencil first, ink the next morning.");
done('10-09', '10-22 10-22', 'Hand in the first tidal height exercise', 'h-ravindra b-tidal', "Eight of ten right. Both mistakes were in the last line.");
done('11-05', '11-19 11-19', 'Learn the light patterns by heart', 'h-chiamaka i-lights', "Chiamaka's rhyme works, though it is not one to say in front of children.");
done('12-04', '12-17 12-17', 'Pass the module one test', 'h-ravindra', "Forty-one out of fifty, with a green tick and the word slower.");
doing('12-10', '2027-01-07', 'Finish the holiday chart exercise', 's-tides', "A day trip round Fallow Island on paper. The second leg is still wrong.", { e: '12-11' });
doing('11-12', '2027-01-14', 'Write one page on Skerry Gap', 's-skerry s-groundings', "Half a page so far, mostly about the forty minutes.", { e: '12-07' });
todo('12-17', '2027-01-17', 'Book Sunday chart sessions with Chiamaka', 'h-chiamaka', "Four Sundays, my table, her biscuits.");
todo('12-17', '2027-01-28', 'Do the practice paper against the clock', 'h-ravindra', "Two hours, no radio, phone in the drawer.");
todo('11-26', '2027-02-11', 'Revise tidal streams until the arrows make sense', 's-tides', "Draw the triangle large. Small triangles are where I go wrong.");
todo('12-03', '2027-03-04', 'Plan the full exam passage as a rehearsal', 'h-bettina', "Ask Bettina to look at it. She will find the part I skipped.");

// Orchard corner
[done, todo, doing, dropped] = ['done', 'todo', 'doing', 'dropped'].map(s => task('p-garden', s));
done('01-31', '02-14 02-15', 'Draw the corner to scale with Paloma', 'h-paloma', "Twelve circles and one path wide enough for a barrow.");
done('02-14', '03-05 03-08', 'Order the rootstock', 'd-rootstock', "Ten, with two spare from the nursery because the bundle had split.");
done('03-10', '03-25 03-31', 'Get the soil tested', 's-soil o-college', "Four jars from four depths. More salt along the wall, as Paloma thought.");
done('07-20', '08-02 08-01', 'Water the grafts through the dry weeks', 'h-siobhan', "The school bed children had a rota and kept to it better than the adults.");
done('09-26', '11-08 11-08', 'Dig the first seven holes', 'h-cuthbert', "Wide and shallow. Cuthbert supervised from an upturned bucket.");
done('10-28', '11-21 11-22', 'Plant the sixty hawthorn whips', 'u-treeweek', "In two staggered lines on the windy side. They look like pencils.");
doing('12-12', '2027-01-10', 'Mulch the seven young trees with seaweed', 'c-seaweed', "Four done. Every bucket gets rinsed twice at the garden tap.", { e: '12-10' });
todo('12-19', '2027-02-06', 'Dig the last five holes before the van comes', 'h-paloma', "Delivery is on the 9th. Do it in a dry week if there is one.");
todo('11-15', '2027-02-13', 'Make five more slates with names', 'h-siobhan i-names', "Her class wants to choose two of the names.");
todo('11-14', '2027-01-24', 'Check stakes and ties after the first gale', 'd-rootstock', "Two fingers of space between tie and trunk.");
todo('12-12', '2027-02-20', 'Plant the early plum beside the hives', 'h-cuthbert', "He has marked the spot with a domino.");
dropped('02-07', '05-02', 'Build a wind wall from old pallets', 'h-paloma', "Six pallets and a good drawing.", { reason: 'Wind goes over a wall and lands harder. We ordered a hedge instead.' });

// Loft
[done, todo, doing, dropped] = ['done', 'todo', 'doing', 'dropped'].map(s => task('p-loft', s));
done('04-06', '04-26 04-30', 'Clear the loft and sort the boxes', 'h-teo', "Nineteen boxes down, eleven back up. Found my school reports and read them all.");
done('04-21', '05-09 05-10', 'Read up on insulating a low roof', 's-insulating', "Wood fibre, and leave a gap for air. Two pages of notes in the house folder.");
done('06-20', '07-22 07-31', 'Have the joists checked', 's-loftsurvey', "They hold if every second one is doubled.");
done('07-22', '08-05 08-10', 'Ask Sione to sketch a stair that turns left', 'h-sione', "Three sketches. The second one keeps the bathroom door.");
todo('08-16', '2027-04-01', 'Look at the loft plan again with fresh eyes', 'd-loft h-teo', "Money first, then the calendar, then the drawings.");
todo('08-16', '2027-04-15', 'Get two written prices for the stair', 'h-sione', "One from Sione and one from somebody who has not eaten at our table.");
todo('10-04', '2027-05-10', 'Let Mum try the stair height on a mock-up', 'h-halina', "Three boxes and a plank will do. Ask her after the knee check.");
dropped('05-09', '07-23', 'Put in a second small bathroom', 's-loftsurvey', "It would have fitted under the ridge.", { reason: 'The pipes would cost more than the whole room.' });

// The half
[done, todo, doing, dropped] = ['done', 'todo', 'doing', 'dropped'].map(s => task('p-race', s));
done('03-02', '03-08 03-10', 'Sign up for the half in September', 'h-tuulikki', "Number 218. Tuulikki got 219 and calls me her elder.");
done('03-04', '03-15 03-15', 'Copy the sixteen-week plan into the calendar', 's-unhurried', "Marked the bake nights first so that they do not collide.");
done('03-20', '03-29 04-01', 'Replace the shoes with the hole', 'a-health', "Half a size up. My toes had been trying to tell me something.");
done('04-29', '06-14 06-15', 'Run the lighthouse hill once a week for six weeks', 's-hills', "Six out of six. The bench at the top is a good place for breakfast.");
done('06-17', '07-26 07-26', 'Keep a sleep note for a month', 's-easymiles', "The weekly total tells me more than any single night.");
done('08-01', '08-29 08-30', 'Run eighteen kilometres on an easy day', 'h-tuulikki', "Two hours, one stop to look at a seal.");
done('09-05', '09-19 09-19', 'Pack the race bag and stop fiddling with it', 'h-teo', "Pins, plaster, dry socks, dates. Teo hid the scales.");
done('09-20', '09-27 09-27', 'Write down what I would do again', 'd-distance', "Same plan, same friend, one more long run.");
dropped('05-20', '06-21', 'Join the fast group on Thursdays', 'o-runners', "Went twice and could not speak either time.", { reason: 'Easy running was working and the course is on Thursdays from autumn.' });

// Recipe book
[done, todo, doing, dropped] = ['done', 'todo', 'doing', 'dropped'].map(s => task('p-book', s));
done('01-11', '01-25 01-25', 'Ask Grandma whether she wants a book at all', 'h-wanda', "Yes, if we leave the swearing in.");
done('02-03', '02-15 02-15', 'Record the first long talk in her kitchen', 'h-wanda s-interview', "Nine recipes and the story of the borrowed goose.");
done('02-16', '03-22 03-22', 'Type up the recordings with Kazik', 'h-kazik', "He did eleven, I did twenty. We argued about commas only once.");
done('03-23', '05-10 05-15', 'Cook every recipe once at home', 'h-teo h-ines', "Thirty-one dinners. The liver dumplings were eaten by adults only.");
done('04-12', '05-17 05-20', 'Find photos for ten of the pages', 'h-halina h-kazik', "Mum had a biscuit tin full of them behind the sewing machine.");
done('04-28', '05-29 05-31', 'Have forty copies printed', 'd-print h-kazik', "Stapled, cream paper, a cover that can be wiped.");
done('06-13', '07-02 07-05', 'Correct the two mistakes in the second list', 'h-wanda', "Two spoons, not two cups, in the horseradish. Slips of paper sent to everyone.");
dropped('03-29', '05-05', 'Add nutrition tables to each recipe', 'h-halina', "Mum suggested it, half seriously.", { reason: 'Grandma asked who would want to know that.' });

// Shared oven days
[todo, doing] = ['todo', 'doing'].map(s => task('p-ovendays', s));
doing('11-30', '2027-01-20', 'Ask twenty neighbours if they would come', 'h-noor a-town', "Eleven asked, nine said yes, one asked if there would be cake.", { e: '12-10' });
todo('12-04', '2027-01-15', 'Find out what the insurance needs', 'h-imke', "Imke offered to read the papers. Check her surname with the class list first.");
todo('11-20', '2027-01-27', 'Write the budget for the hearth grant', 'u-hearth', "One page. Bricks, a roof, wood for six days, a box of gloves.", { e: '12-08' });
todo('12-01', '2027-01-22', 'Ask two people for support letters', 'h-paloma h-siobhan u-hearth', "Short ones. The fund wants to hear from neighbours, not from committees.");
todo('11-18', '2027-02-15', 'Visit the shared oven on Fallow Island', 'h-petra', "First Saturday of a month. Ask at the ferry kiosk for Petra.");
todo('11-29', '2027-01-29', 'Ask Rui what a small outdoor oven would cost', 'h-rui i-swapday', "Also ask whether it could sit on a trailer without cracking.");

// Around the house, health, town
[done, todo, doing] = ['done', 'todo', 'doing'].map(s => task('', s));
done('01-30', '02-06 02-07', 'Replace the pipe above the bath', 'a-home h-teo', "New copper, two valves, and now we both know where the main tap is.");
done('09-12', '10-17 10-31', 'Have the stove and chimney swept', 'a-home', "Half a bucket of soot and one very old nest.");
done('11-10', '12-12 12-12', 'Make two paper boats for the lantern walk', 'h-ines h-bram e-lanterns', "Gaff rig, tan sail, one candle each. Bram's steers to the left.");
done('12-01', '12-20 12-20', 'Dig out the sofa bed and air the blankets', 'a-family h-halina', "Ready for the 23rd. The big pot has its own shelf now.");
doing('12-13', '12-23', 'Finish the presents for the children', 'h-ines h-bram a-family', "A chart of the harbour for Ines is framed. Bram's crab trap needs a lid.", { e: '12-12' });
todo('12-07', '2027-01-11', 'Ask about the accordion teacher', 'h-ines a-family', "There is one on Gannet Street, above the roastery. Borrow before buying.", { e: '12-14' });
todo('10-04', '2027-01-14', 'Go with Mum to the knee check', 'h-halina a-family', "Write her questions down beforehand. She forgets them on purpose.");
todo('11-08', '2027-03-14', 'Repoint the wall on the sea side', 'a-home', "Lime, not cement. Ask Rui for the leftover putty.");
todo('12-20', '2027-04-03', 'Pick a coast path weekend with Tuulikki', 'h-tuulikki a-health', "Two days, light bags, a bed in the middle.");
