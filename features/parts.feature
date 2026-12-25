Feature: The project's own parts, over MCP
  A fresh session asks about the part it will work on, in the project's terms, and gets how it connects to the rest.
  Everything is read from the files as they are now, so there is no map to keep up to date.

  Background:
    Given a small game with two systems, a level file and a scene

  Scenario: A folder that git does not know
    Given the project is not under git
    When the session asks about "a goblin"
    Then it is told "is it a git project?"

  Scenario: Starting from nothing
    When the session asks about ""
    Then it is told "core/"
    And it is told "levels/"
    And the answer is under 3000 characters

  Scenario: A task in plain words leads to the code for it
    When the session asks about "make the door open more slowly"
    Then the first file it is told is "core/door.gd"
    And it is told "tests/test_door.gd"

  Scenario: What a name connects to
    When the session asks about "open_door"
    Then it is told "core/door.gd:7"
    And it is told "core/key.gd"

  Scenario: Who hears a signal, from code and from scenes
    When the session asks about "opened"
    Then it is told "core/hud.gd"
    And it is told "core/room.tscn"

  Scenario: What a file uses and what uses it
    When the session asks about "core/key.gd"
    Then it is told "uses core/door.gd (open_door)"
    And it is told "defines"

  Scenario: A scene in the names an engine's tools take
    When the session asks about "core/room.tscn"
    Then it is told "res://core/room.tscn"
    And it is told "node Walls/Door: Node2D, core/door.gd"
    And it is told "signal opened from Walls/Door to ., method _on_opened"

  Scenario: What the engine's editor just saved is seen
    Given the session has asked about "core/room.tscn"
    When the engine adds a node "Lamp" to "core/room.tscn"
    And the session asks about "core/room.tscn"
    Then it is told "node Lamp: Sprite2D"

  Scenario: Ordinary words are not connections
    When the session asks about "core/key.gd"
    Then it is not told "hud.gd"

  Scenario: Content is part of the project
    When the session asks about "levels/one.json"
    Then it is told "goblins.speed = 3"
    And it is told "read by core/door.gd"

  Scenario: A value inside content is found by its name
    When the session asks about "how fast are the goblins, their speed"
    Then the first file it is told is "levels/one.json"
    And it is told "goblins.speed = 3 (line 4)"

  Scenario: What is said in the game is part of it
    Given the farmer's talk "core/farmer.dialogue" with a part "about_goblins"
    When the session asks about "about_goblins"
    Then it is told "core/farmer.dialogue:4"
    When the session asks about "who tells of the goblins that steal turnips"
    Then the first file it is told is "core/farmer.dialogue"

  Scenario: Older C, with the function's name on a line of its own
    Given the project has C code in the style of 1993
    When the session asks about "P_DamageMobj"
    Then it is told "p_inter.c:2"
    And it is told "p_spec.c:3 in P_Slime"
    And it is not told "tests: p_spec.c"

  Scenario: Nothing matches
    When the session asks about "zeppelin"
    Then it is told "Nothing"

  Scenario: The answer follows the files
    Given the session has asked about "open_door"
    When "core/hud.gd" also calls "open_door"
    And the session asks about "open_door"
    Then it is told "core/hud.gd"

  Scenario: Several places in one call
    When the session looks at "core/door.gd:7-9, core/key.gd"
    Then it is told "func open_door"
    And it is told "extends Node"

  Scenario: Searching the text
    When the session searches for "OPEN_DOOR"
    Then it is told "core/key.gd:5"
    And it is told "in use_key"

  Scenario: A change over two files, tested once
    When the session changes "SPEED = 2" to "SPEED = 1" in "core/door.gd" and "keys = 1" to "keys = 2" in "core/key.gd"
    Then both files have the new text
    And the tests ran once, with "tests/test_door.gd"

  Scenario: All or nothing
    When the session changes "SPEED = 2" to "SPEED = 1" in "core/door.gd" and "not there" to "x" in "core/key.gd"
    Then it is refused with "nothing was changed"
    And no file has changed

  Scenario: Text that is there twice
    When the session changes "opened" to "x" in "core/door.gd" and "keys = 1" to "keys = 2" in "core/key.gd"
    Then it is refused with "2 times"
    And no file has changed

  Scenario: Failing tests are shown
    Given the tests will fail
    When the session changes "SPEED = 2" to "SPEED = 1" in "core/door.gd" and "keys = 1" to "keys = 2" in "core/key.gd"
    Then it is told "FAILED"

  Scenario: Windows line endings are kept
    Given "core/door.gd" has Windows line endings
    When the session changes "SPEED = 2" to "SPEED = 1" in "core/door.gd" and "keys = 1" to "keys = 2" in "core/key.gd"
    Then "core/door.gd" still has only Windows line endings

  Scenario Outline: It stays inside the project
    When the session looks at "<path>"
    Then it is refused with "not a file of this project"

    Examples:
      | path            |
      | ../secret.txt   |
      | .git/config     |
      | .env            |

  Scenario: It cannot change git's own files or the session's rules
    When the session changes "a" to "b" in ".git/config" and "c" to "d" in ".claude/settings.json"
    Then it is refused with "not a file of this project"

  Scenario: Starting a session with it
    When I start a session with the parts
    Then Claude Code is given the project server and may read with it without asking
    And changing files with it still has to be allowed

  Scenario: Matching parts go along with a request, with nothing asked of the model
    When I ask "make the door open more slowly" in a session with hints
    Then the hint names "core/door.gd: open_door:7"

  Scenario Outline: No hint when the request has nothing to do with the code
    When I ask "<request>" in a session with hints
    Then there is no hint

    Examples:
      | request                    |
      | Write a haiku about autumn |
      | Thanks, that looks good    |
      | commit and push it         |

  Scenario: The kept index follows the files
    Given I have asked "make the door open more slowly" in a session with hints
    When "core/door.gd" is renamed to "core/gate.gd"
    And I ask "make the door open more slowly" in a session with hints
    Then the hint names "core/gate.gd: open_door:7"
    And the hint does not name "core/door.gd"

  Scenario: A big project, read on several cores, gives the same index
    Given 230 more source files
    When the index is made in one go, and again file by file
    Then both have the same parts and words

  Scenario: The kept index stays out of git
    Given I have asked "make the door open more slowly" in a session with hints
    Then git sees no index file

  Scenario: A damaged index does not stop the session
    Given the index of parts holds rubbish
    When I ask "make the door open more slowly" in a session with hints
    Then the hook ends without an error for the session
    And the hint names "core/door.gd: open_door:7"

  Scenario: Many sessions starting at once
    When 6 sessions with the parts start at the same moment
    Then all 6 have started

  Scenario: The tool to begin with is seen without a search
    When I list the tools of the parts server
    Then "about" is one that Claude Code always shows

  Scenario: A large project is read once, not in every session
    Given 330 more source files
    And the session has asked about "open_door"
    When "extra/thing_7.py" also calls "open_door"
    And a new session asks about "open_door"
    Then it is told "extra/thing_7.py"
    And only "extra/thing_7.py" was read again

  Scenario: The index of a large project does not touch my files or git's
    Given 330 more source files
    And everything is committed
    When the session asks about "open_door"
    Then the index is in ".claude/lean/parts.db"
    And git has nothing to commit, and its own folder and my files are as they were

  Scenario: The index of a small project is not written anywhere
    When the session asks about "open_door"
    Then there is no ".claude/lean" folder

  Scenario: Following a chain through the code
    Given two classes that both have a function "step"
    When the session asks about "Tween::step, process_tweens"
    Then it is told "scene/tween.cpp:3-7: bool Tween::step(double delta) {"
    And it is told "calls start_tweeners scene/tween.cpp:8"
    And it is told "scene/tree.cpp:5 in process_tweens"
    And it is told "calls step (2 places)"
    And it is told "scene/tree.cpp:3-6: void SceneTree::process_tweens(double delta) {"
    And "scene/tree.cpp:5" comes before "editor/progress.cpp"

  Scenario: C functions that return a struct or an enum go by their own name
    Given a C file with "enum dipl_reason can_make_treaty(int a)" and "struct player *civil_war(int b)"
    When the session asks about "can_make_treaty, civil_war"
    Then it is told "common/treaty.c:1-5: enum dipl_reason can_make_treaty(int a)"
    And it is told "common/treaty.c:6-9: struct player *civil_war(int b)"

  Scenario: A question that holds a name of the code is about that name
    Given two classes that both have a function "step"
    When the session asks about "Tween::step callers and overrides, including tests"
    Then it is told "scene/tree.cpp:5 in process_tweens"
    When the session asks about "who starts process_tweens, and when?"
    Then it is told "scene/tree.cpp:3"

  Scenario: The project's own code comes before code of others that it holds
    Given the project holds a copy of its own "core/door.gd" as "thirdparty/door/door.gd"
    When the session asks about "make the door open more slowly"
    Then the first file it is told is "core/door.gd"

  Scenario: A name with very many callers still has them all in one answer
    Given 30 files that each call "open_door" twice
    When the session asks about "open_door"
    Then it is told "61 places in 31 files name it:"
    And it is told "extra/caller_29.gd: go 2,3"
    And the answer is under 3000 characters

  Scenario: In C, a variable of a struct's type is not taken for the function around it
    Given a C function "remove_all" that declares "struct tile *here;" and "enum kind why = NONE;" and then calls "wipe_unit"
    When the session asks about "wipe_unit"
    Then it is told "in remove_all: wipe_unit(here);"

  Scenario: An index made by an older version is made anew
    Given 330 more source files
    And the session has asked about "open_door"
    And the index is marked as made by an older version
    When a new session asks about "open_door"
    Then it is told "core/key.gd"
    And the index is of this version

  Scenario: The answer to a task shows the lines that say so
    When the session asks about "a bigger speed makes the door slower"
    Then the first file it is told is "core/door.gd"
    And it is told "8 in open_door: # slides open; a bigger speed is slower"

  Scenario: A report that only mentions a name is about what it reports
    When the session asks about "open_door() lets every goblin through when the room is dark and the lamp is out"
    Then it is told "open_door is defined at core/door.gd:7"
    And it is not told "places in"

  Scenario: Past commits tell where a thing is changed, even when no word of the code does
    Given a commit "Fix the creaking noise of hinges" that changed "core/key.gd"
    When the session asks about "creaking noise from the hinges"
    Then the first file it is told is "core/key.gd"

  Scenario: A new commit is known at the next question
    Given the session has asked about "open_door"
    And a commit "Fix the creaking noise of hinges" that changed "core/key.gd"
    When the session asks about "creaking noise from the hinges"
    Then the first file it is told is "core/key.gd"

  Scenario: A header and its source are one row
    Given the source file "eng/pump.h" says "struct pump { int litres; };"
    And the source file "eng/pump.c" says "int pump_litres(struct pump *p)\n{\n\treturn p->litres;\n}"
    When the session asks about "how many litres the pump holds"
    Then the first file it is told is "eng/pump.c"
    And it is told "(and pump.h)"

  Scenario: Saying that a class exists does not define it
    Given the source file "eng/valve.h" says "class Valve {\n\tint open;\n};"
    And the source file "eng/pipe.h" says "class Valve;"
    When the session asks about "Valve"
    Then it is told "eng/valve.h:1"
    And it is not told "eng/pipe.h:1-1"

  Scenario: A word made of two finds either
    Given the source file "eng/sign.gd" says "func turn_sign(way):\n\tframe = way"
    And the source file "eng/post.gd" says "func send_post(letter):\n\tletter.go()"
    When the session asks about "a signpost that turns no way"
    Then the first file it is told is "eng/sign.gd"

  Scenario: Calls in a bug report are not a question about callers
    When the session asks about "the counting is off after open_door is called while a goblin stands in the room"
    Then it is not told "places in"

  Scenario: A list of callers is never less than a search would give
    Given the source file "docs/doors.txt" says "open_door is called at noon"
    When the session asks about "open_door"
    Then it is told "open_door is also in files that are not read as code: docs/doors.txt"

  Scenario: A list of callers says when it is all there is
    When the session asks about "open_door"
    Then it is told "A search of all files in git finds no other file with open_door in it"

  Scenario: Objective-C calls into C++
    Given the source file "mac/main.mm" says "int main(int argc, char **argv) {\n\tstart_engine(argc);\n}"
    And the source file "eng/start.cpp" says "void start_engine(int n) {\n\trun(n);\n}"
    When the session asks about "start_engine"
    Then it is told "mac/main.mm:2 in main"
