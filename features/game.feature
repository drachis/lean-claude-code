Feature: The game as software with an MCP of its own
  The .game/ folder in the game's repo says what the game is made of and what it can do. Those become tools, in the game's own words.
  The engine's MCP server stays what it is: this one knows the game, that one knows the editor.

  Background:
    Given a small game with two systems, a level file and a scene
    And its .game folder declares levels, enemies, timings and the action "play_level"

  Scenario: What the game is made of
    When the session asks for things
    Then it is told "level (1): A level of the game"
    And it is told "enemy (2): Something that chases the player"
    And it is told "play_level"

  Scenario: What the player goes through comes first
    When the session asks for things
    Then the first line it is told is "moment door_opens: The door slides open and the way on lights up"

  Scenario: A moment, from what the player sees down to the code
    When the session asks for the "moment" called "door_opens"
    Then it is told these in order
      | text                                                   |
      | The door slides open and the way on lights up          |
      | tuned by timing fade.length = 0.25                     |
      | lives in core/door.gd:7 (open_door)                    |
      | for the engine's tools: scene res://core/room.tscn     |
      | tests: tests/test_door.gd                              |

  Scenario Outline: Asked in a player's words
    When the session asks about "<ask>"
    Then the first line it is told is "<answer>"

    Examples:
      | ask                                     | answer                                                    |
      | the way out should appear faster        | door_opens: The door slides open and the way on lights up |
      | make it nicer when the door opens       | door_opens: The door slides open and the way on lights up |
      | players miss the exits                  | door_opens: The door slides open and the way on lights up |

  Scenario: A moment is the whole answer
    When the session asks about "make it nicer when the door opens"
    Then it is not told "class RoomDoor"
    And it is told "ask about a file, function or constant by name"

  Scenario: Code words still lead to the code
    When the session asks about "watch"
    Then it is not told "door_opens"

  Scenario: What the playtester can already do is named, so that nobody works it out again
    Given the playtester knows the move "win_ink_fight": "Wins a fight by bouncing ink into the pot"
    When the session asks about "bounce the ink into its pot"
    Then it is told "Solved already, in .game/moves/win_ink_fight.py"
    When the session asks about "make it nicer when the door opens"
    Then it is not told "Solved already"

  Scenario: A moment can point at design notes too
    Given door_opens also lives in the notes "notes/door.md"
    When the session asks about "the exit is hard to see"
    Then it is told "see also notes/door.md"
    And it is not told "NOT THERE ANY MORE"

  Scenario: A moment whose code has moved says so
    Given the function "open_door" is renamed to "slide_door"
    When the session asks for the "moment" called "door_opens"
    Then it is told "core/door.gd:open_door: NOT THERE ANY MORE"

  Scenario: One wrong name does not take the other moments away
    Given door_opens is said to be tuned by "constant:fade.length"
    When the session asks for things
    Then it is told "moment door_opens"
    And it is told "To correct:"
    And it is told "NO KIND OF THING 'constant'"

  Scenario: The things of one kind
    When the session asks for things of kind "enemy"
    Then it is told "goblin: health = 3, speed = 1.5"
    And it is told "ogre: health = 9"

  Scenario: One thing, and how it connects
    When the session asks for the "enemy" called "goblin"
    Then it is told "health = 3  (data/enemies.json:2)"
    And it is told "data/enemies.json is read by core/spawner.gd"

  Scenario: Things in lists inside lists go by their own names
    Given the game has worlds with stages inside, declared as "stage" under "worlds.*.stages"
    When the session asks for things of kind "stage"
    Then it is told "Meadow: name"
    And it is told "Cellar: name"
    When the session sets "coins" of the "stage" called "Cellar" to 7
    Then it is told "coins: 2 -> 7  (data/worlds.json:3)"

  Scenario: A game that keeps its numbers in the code
    Given the game has "cart.lua" with the numbers of its "rule" things
    When the session sets "value" of the "rule" called "LIVES" to 5
    Then it is told "value: 3 -> 5  (cart.lua:2)"
    And "cart.lua" still says "-- boats you can lose"
    When the session asks for things of kind "rule"
    Then it is told "BOATS: (180, 80)"
    When the session sets "value" of the "rule" called "BOATS" to 5
    Then it is refused with "not a single value: use change()"

  Scenario: A game that keeps tables as text in its code, as PICO-8 games do
    Given the game has "data.lua" with a table of its "gun" things
    When the session asks for things of kind "gun"
    Then it is told "minigun: "
    And it is told "colour = 10"
    When the session sets "damage" of the "gun" called "minigun" to 5
    Then it is told "damage: 10 -> 5  (data.lua:5)"
    And "data.lua" still says "minigun,10,xx.x,5"
    When the session sets "pattern" of the "gun" called "minigun" to "x.x."
    Then "data.lua" still says "minigun,10,x.x.,5"

  Scenario: A new value cannot break a table
    Given the game has "data.lua" with a table of its "gun" things
    When the session sets "pattern" of the "gun" called "minigun" to "x,x"
    Then it is refused with "cannot hold a comma"
    And "data.lua" still says "minigun,10,xx.x,10"

  Scenario: Two rows of a table with the same name are told apart
    Given the game has "data.lua" with a table of its "gun" things
    When the session sets "damage" of the "gun" called "rocket 2" to 9
    Then "data.lua" still says "rocket,9,x...,20"
    And "data.lua" still says "rocket,8,..x.,9"

  Scenario: A game that keeps its numbers in one Lua table
    Given the game has "params.lua" with the "knob" things in one table
    When the session asks for things of kind "knob"
    Then it is told "p.tax: 2"
    And it is not told "{"
    When the session sets "value" of the "knob" called "p.tax" to 3
    Then it is told "value: 2 -> 3  (params.lua:3)"
    And "params.lua" still says " tax=3,   -- 2 points at the start"

  Scenario: Changing a value touches only that value
    When the session sets "health" of the "enemy" called "goblin" to 5
    Then "data/enemies.json" differs only by "3" becoming "5"
    And it is told "health: 3 -> 5"
    And the tests ran once, with "tests/test_spawner.gd"

  Scenario: A value in an engine's own file format
    When the session sets "value" of the "timing" called "fade.length" to 0.4
    Then it is told "0.25 -> 0.4"
    And "data/timing.cfg" differs only by "0.25" becoming "0.4"

  Scenario Outline: A change that would break the data is refused
    When the session sets "<key>" of the "<kind>" called "<name>" to <value>
    Then it is refused with "<says>"
    And no file has changed

    Examples:
      | kind   | name   | key    | value  | says                    |
      | enemy  | goblin | health | "lots" | is a number             |
      | enemy  | goblin | armour | 2      | health, speed           |
      | enemy  | dragon | health | 2      | goblin, ogre            |
      | weapon | sword  | damage | 2      | enemy, level, timing    |

  Scenario: The game's own action is a tool
    When the session calls "play_level" with level "one"
    Then it is told "playing one"
    And it is told "Next: look at it with the engine's run_project"

  Scenario Outline: An action only takes what the game has
    When the session calls "play_level" with level "<level>"
    Then it is refused with "one"

    Examples:
      | level        |
      | nine         |
      | one; rm -rf  |
      | --quit       |

  Scenario: A new thing is there at once
    When a level "two" is added to the game
    And the session calls "play_level" with level "two"
    Then it is told "playing two"

  Scenario: A mistake in one file is said, and the rest goes on
    Given ".game/things/enemy.toml" has a mistake in it
    When the session asks for things
    Then it is told ".game/things/enemy.toml: it needs files, and each as one of file, entry, value"
    And it is told "moment door_opens"
    And it is told "level (1)"
    And the session can still ask about "open_door"

  Scenario: An action cannot take the name of a tool that is there already
    Given the game's action is called "set"
    When the session asks for things
    Then it is told ".game/actions/set.toml: an action cannot be called set"

  Scenario: Without a .game folder there are only the project tools
    Given the game has no .game folder
    Then the tools are "about, look, change, things"
    When the session asks for things
    Then it is refused with ".game/ says nothing yet"

  Scenario: A first description is drafted from the project
    Given the game has no .game folder
    When I ask for a draft
    Then the draft has the kinds "enemies, timing" and is valid

  Scenario: Playing the game to learn it is a prompt a person can pick
    Then the server offers the prompt "explore", which says "Play before you read any code"

  Scenario: Finished tasks teach a moment the words people use
    Given these tasks were finished
      | request                                | ended up in              |
      | the gate is too slow                   | core/door.gd:open_door   |
      | players miss the gate                  | core/door.gd:open_door   |
      | a sparkle there would help             | core/door.gd:open_door   |
    When I run the retro
    Then it proposes "also 'gate', from 2 tasks"
    And it does not propose "sparkle"
    And the .game folder has not changed
    When I run the retro and apply it
    Then only ".game/words.txt" in the .game folder has changed
    And asking about "gate" now leads to "door_opens"

  Scenario: Tasks that a moment led astray add the place they ended up in
    Given these tasks were finished
      | request                       | ended up in                |
      | the exit is hard to see       | core/spawner.gd:spawn_all  |
      | make the way out brighter     | core/spawner.gd:spawn_all  |
    When I run the retro
    Then it proposes "where + 'core/spawner.gd:spawn_all', from 2 tasks"

  Scenario: A place the moment already has is not added again
    Given these tasks were finished
      | request                       | ended up in    |
      | the exit is hard to see       | core/door.gd:  |
      | make the way out brighter     | core/door.gd:  |
    When I run the retro
    Then it proposes "Nothing to correct."

  Scenario: What was done through an engine's MCP leaves a trail too
    Given a session with trails asked "Make the exit portal glow brighter"
    When it uses the engine tool "mcp__godot__save_scene" on "res://core/room.tscn"
    And the session ends
    Then the map leads from "portal" to "core/room.tscn"

  Scenario: The game's repo holds the game's own words, and none of the tooling
    When I set the project up with trails and the retro has been applied
    Then no program was added to the game's repo
    And git shows only settings, notes and the .game folder

  Scenario: Two people add different moments
    When one person adds the moment "secret_room" and another adds the moment "game_over"
    Then the branches merge without a conflict
    And the session is told of the moments "door_opens, secret_room, game_over"

  Scenario: Two people add words for the same moment
    When one person teaches "door_opens" the word "gate" and another the word "hatch"
    Then the branches merge without a conflict
    And asking about "gate" now leads to "door_opens"
    And asking about "hatch" now leads to "door_opens"

  Scenario: Two people add places to different moments
    Given the moment "secret_room" is there for both
    When one person adds a place to "door_opens" and another adds a place to "secret_room"
    Then the branches merge without a conflict

  Scenario: Two people describe the same moment differently
    When one person says of "door_opens" "It creaks" and another says "It slides"
    Then git asks a person to choose
    And until then the session is told ".game/moments/door_opens.toml: a merge was not finished here"

  Scenario: A build server can check the description
    When the check runs
    Then the description is right
    Given the function "open_door" is renamed to "slide_door"
    When the check runs
    Then the check fails with ".game/moments/door_opens.toml: lives in core/door.gd:open_door: NOT THERE ANY MORE"

  Scenario Outline: The plugin's hooks keep quiet where trails were not asked for
    When the plugin's "<hook>" hook runs
    Then it says nothing and leaves nothing in the project

    Examples:
      | hook   |
      | prompt |
      | tool   |
      | stop   |

  Scenario: With the plugin on, setup adds no hooks of its own
    Given the project turns the lean plugin on
    When I set the project up with trails
    Then there are no hooks in the project's settings
    And ToolSearch stays on, as the plugin's tools may load through it
    And the plugin's "prompt" hook makes the project's trails

  Scenario: The retro says how to start when nothing has been remembered
    When I run the retro
    Then it proposes "Nothing is remembered here yet"
    And it proposes "--remember"

  Scenario: Remembering can be turned on without the cheaper-sessions setup
    When I turn remembering on
    Then the plugin's "prompt" hook makes the project's trails
    And git shows only the settings of the trails
    And no other setting of the project has changed

  Scenario: What was asked stays out of git, even in a trails folder made by hand
    Given an empty trails folder made by hand
    Then the plugin's "prompt" hook makes the project's trails
    And git shows only the settings of the trails

  Scenario: What two explorers found in different parts of the world comes together
    Given another copy where "tower_falls" says "The tower comes down" and lives in "core/hud.gd"
    And a third copy where "key_glints" says "The key glints in the dark" and lives in "core/door.gd"
    When their finds are merged and applied
    Then it proposes "tower_falls.toml: new"
    And it proposes "key_glints.toml: new"
    And nothing is left to settle
    And the description is right after a check

  Scenario: Two who found the same moment keep what both know of it
    Given another copy where "door_opens" also is called "portcullis" and lives in "core/hud.gd" too
    When their finds are merged and applied
    Then "door_opens" knows "portcullis" and "exit"
    And "door_opens" lives in "core/door.gd" and "core/hud.gd"
    And every comment in the moment's file is still there

  Scenario: Two who tell one moment differently are both heard
    Given another copy where "door_opens" says "The door creaks open" instead
    When their finds are merged and applied
    Then it proposes "The door creaks open"
    And it proposes "To settle"
    And the project's "door_opens" says what it said before

  Scenario: One name for two parts of the world makes two moments
    Given another copy where "door_opens" is about "core/hud.gd" and nothing else
    When their finds are merged and applied
    Then it proposes "door_opens_2.toml: give both names that tell them apart"
    When their finds are merged and applied
    Then it proposes "Nothing new to take in"

  Scenario: Two names for what may be one moment are pointed out, not joined
    Given another copy where "gate_lifts" says "The gate goes up" and lives in "core/door.gd:open_door"
    When their finds are merged and applied
    Then it proposes "door_opens and gate_lifts may be one moment: both live in core/door.gd:open_door"

  Scenario: One explorer's two moments in the same code are two on purpose
    Given another copy where "gate_lifts" says "The gate goes up" and lives in "core/hud.gd:draw"
    And it also has "gate_drops", which says "Spikes come down behind you" and lives in "core/hud.gd:draw"
    When their finds are merged and applied
    Then nothing is left to settle

  Scenario: The one who got there says how
    Given a moment "sea_ends" nobody reached here, which another copy reached by "sail east for 40 seconds"
    When their finds are merged and applied
    Then "sea_ends" is reached by "sail east for 40 seconds"

  Scenario: A merge shows what it would do before it does it
    Given another copy where "tower_falls" says "The tower comes down" and lives in "core/hud.gd"
    When their finds are merged
    Then it proposes "tower_falls.toml: new"
    And no file of the project has changed

  Scenario: A world with hundreds of moments does not fill a session
    Given 300 more moments
    When the session asks for things
    Then it is told "more: about(ask=...)"
    And the answer is shorter than 6000 characters

  Scenario: Hundreds of moments whose code has moved do not fill a session either
    Given 300 more moments
    And the function "open_door" is renamed to "slide_open"
    And the file they all live in is gone
    When the session asks for things
    Then it is told "more, which game.py --check lists"
    And the answer is shorter than 9000 characters
