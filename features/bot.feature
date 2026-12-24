Feature: A playtester that costs no tokens
  Routines in Python play the game. OpenCV sees what looks different. A model is only asked about what is left.
  A small world takes Godot's place here, so these run anywhere.

  Background:
    Given a field with a farmer, a guard and a flag that waves

  Scenario: A routine plays through
    Given the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "ok  greet"
    And the bot ends well

  Scenario: The player goes around what is in the way
    Given a wall between the player and the farmer
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "ok  greet"

  Scenario: Where a routine cannot go on, the gap says what it tried and what was there
    Given the farmer has left
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "GAP greet"
    And it says "there is no 'Farmer' in field.tscn. On the screen: Guard1, Player"
    And it says "greet.py line"
    And it says "picture:"
    And the bot ends badly
    And the routine is as it was

  Scenario: A game that does not do what it should is a gap too
    Given the farmer now says "Go away"
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "GAP greet"

  Scenario: A repair that expects less than before is pointed out
    Given the committed routine "greet" that walks to the farmer, talks and expects "carrots"
    And someone took what it expects out of "greet"
    When the bot plays
    Then it says "NO LONGER EXPECTED"

  Scenario: Roaming is like a curious player
    When the bot roams
    Then it says "Farmer (people/farmer.gd): interact -> 'Hello there'; 'My carrots are ready'"
    And it talked once
    And it attacked only at the guard

  Scenario: A tester tries everything
    When the bot roams and tries everything
    Then it attacked at the farmer too

  Scenario: What roaming finds becomes a routine without a model
    When the bot roams and writes
    Then it says "written, and played again: .game/routines/interact_farmer.py"
    When the bot plays
    Then it says "ok  interact_farmer"

  Scenario: The same look is no change, though something in it waves
    Given the routine "look" that looks at the field, accepted
    When the bot plays
    Then it does not say "LOOKS DIFFERENT"

  Scenario: A routine can hold still what follows the clock
    Given the routine "look" that looks at the field, accepted
    And the guard is drawn in another colour
    And "look" holds the guard's coat to 200
    When the bot plays
    Then it does not say "LOOKS DIFFERENT"

  Scenario: Holding something that is not there is said, not passed over
    Given the routine "look" that looks at the field, accepted
    And "look" holds the guard's hat to 200
    When the bot plays
    Then it says "nothing in the game to hold: Guard1.hat"

  Scenario: A change of look leads to the file that draws it
    Given the routine "look" that looks at the field, accepted
    And the guard is drawn in another colour
    When the bot plays
    Then it says "LOOKS DIFFERENT at field"
    And it says "Guard1, made by people/guard1.gd"
    And it does not say "people/farmer.gd"
    And it does not say "people/flag.gd"

  Scenario: The player's picture is judged with its polish: an effect that is lost is told by name
    Given the routine "look" that looks at the field, accepted
    And the clouds are lost
    When the bot plays
    Then it says "LOOKS DIFFERENT at field"
    And it says "light, weather or another effect, not the things under it"
    And it says "effects no longer there: Clouds"
    And it does not say "made by"

  Scenario: Night is not a fault of the day, but a spot not seen before
    Given a game whose hour changes how it looks
    And the routine "look" that looks at the field, accepted
    And it is now 22 o'clock in the game
    When the bot plays
    Then it says "picture field was not seen before at hour 22"
    And it says "are as at hour 10"
    And it does not say "LOOKS DIFFERENT"

  Scenario: At a spot not seen before, the things in it are still compared
    Given a game whose hour changes how it looks
    And the routine "look" that looks at the field, accepted
    And it is now 22 o'clock in the game
    And the guard is drawn in another colour
    When the bot plays
    Then it says "Guard1, made by people/guard1.gd"
    And it does not say "people/farmer.gd"

  Scenario: Each spot keeps its own picture, and the hour goes round
    Given a game whose hour changes how it looks
    And the routine "look" that looks at the field, accepted
    When the bot plays at hour 23.9 and accepts
    And it is now 0.1 o'clock in the game
    And the bot plays
    Then it does not say "not seen before"
    And it does not say "LOOKS DIFFERENT"
    When it is now 10 o'clock in the game
    And the bot plays
    Then it does not say "not seen before"
    And it does not say "LOOKS DIFFERENT"

  Scenario: A move, once known, is used wherever it fits
    Given the move "beat_guard" that hits a guard three times
    When the bot roams and writes
    Then it says "move beat_guard: done"
    And it says "written, and played again: .game/routines/go_to_beat_guard.py"

  Scenario: A move that does not work out is told, and the rest is still explored
    Given the move "beat_guard" that hits a guard three times from too far away
    When the bot roams
    Then it says "move beat_guard: expected: the guard is beaten"
    And it says "Farmer (people/farmer.gd): interact"

  Scenario: A routine that asks for a move nobody has written is a gap
    Given the routine "win" that uses the move "beat_dragon"
    When the bot plays
    Then it says "there is no move 'beat_dragon' in .game/moves/; there is none"

  Scenario: A level is finished when the game itself goes on to the next
    Given the field leads on in the north
    And the move "go_north" that walks out
    When the bot plays the field to its end
    Then it says "finished: the game went on to next.tscn"
    And the bot ends well

  Scenario: A level the game does not leave is not finished
    Given the move "go_north" that walks out
    When the bot plays the field to its end
    Then it says "GAP finish-field"
    And it says "field.tscn is not finished"
    And the bot ends badly

  Scenario: A quiet cinematic at the end is waited out, though a move went wrong before
    Given the way north ends in a cinematic of 20 seconds without the player
    And the move "go_north" that walks out
    When the bot plays the field to its end
    Then it says "is gone"
    And it says "finished: the game went on to next.tscn"
    And the bot ends well

  Scenario: Where the bot is stuck, it tells what the engine has there
    Given a wall with no way around it
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "stuck at"
    And it says "there is Field/Wall (StaticBody2D, field.tscn)"

  Scenario: Where nothing is in the way, the game itself holds the player, and the bot waits
    Given the game holds the player still for 8 seconds on the way
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then the bot ends well

  Scenario: When a value of the game changes, it says what the bot was doing
    Given the move "beat_guard" that hits a guard three times
    And the routine "win" that uses the move "beat_guard"
    When the bot plays, watching "guard.gd:hits"
    Then it says "Guard1.hits 0 -> 1"
    And it says "Guard1.hits 2 -> 3"
    And it says "in do line"

  Scenario: A move can use what a person has shown
    Given a person has shown the field
    And the move "beat_guard" that goes where they stood for "hits"
    And the routine "win" that uses the move "beat_guard"
    When the bot plays
    Then the bot ends well

  Scenario: It aims at any angle with a controller's stick, and leaves the mouse to the user
    Given the routine "aim" that aims to 3 right and 4 down and notes the stick
    When the bot plays
    Then it says "stick [0.6, 0.8]"

  Scenario: In a game without a stick to aim, it says so
    Given a game without a stick to aim
    And the routine "aim" that aims to 3 right and 4 down and notes the stick
    When the bot plays
    Then it says "no stick of a controller does aim_left"

  Scenario: A sign that stays on the screen is no talk to go through
    Given a sign on the screen that always says "Move with the arrows and talk to people"
    And the routine "stroll" that walks about and then goes through what is said
    When the bot plays
    Then it says "ok  stroll"
    And it pressed nothing to go on

  Scenario: A thing that is taken by coming close needs no pressing
    Given the farmer is gone as soon as the player comes close
    And the routine "take" that uses the farmer until there is none
    When the bot plays
    Then it says "ok  take"

  Scenario: A dead end sends the player far around
    Given a wall so long that the way around it leads far away
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "ok  greet"

  Scenario: A mistake in a routine is a gap to repair, with its line
    Given the routine "oops" with a mistake in it
    When the bot plays
    Then it says "an error in the routine or move: ZeroDivisionError"
    And it says "oops.py line 2"

  Scenario: What a level needs is learned first, and a failed lesson gets another try
    Given the field needs what a player learns in the school
    And the lesson goes wrong the first 2 times
    When the bot plays "of_the_field"
    Then it says "ok  of_the_field"

  Scenario: A lesson that never works is the gap, not the level
    Given the field needs what a player learns in the school
    And the lesson goes wrong the first 9 times
    When the bot plays "of_the_field"
    Then it says "in school.tscn, played first for what a player learns there"

  Scenario: A game that stops at the start is a gap, not a crash of the bot
    Given a game that stops right at the start
    And the routine "greet" that walks to the farmer, talks and expects "carrots"
    When the bot plays
    Then it says "GAP greet"
    And it says "the game stopped, or did not answer"
