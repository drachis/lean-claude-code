---
name: explore
description: Play the game as a new player would, and write down what players go through in the game's .game/ folder.
argument-hint: "[part of the game]"
disable-model-invocation: true
---
Get to know this game as a player does, and write that down in the .game/ folder at the top of the project.

The part of the game to explore, or the whole of it if none is named here: $ARGUMENTS

If you have neither a play tool nor an engine's tools that run the game, stop now and say so, as nobody can write down what they did
not see. Do not search the computer for the engine, and do not start it from a shell: it could take over the person's screen.

1. Play before you read any code. Use the play tool if there is one, else the engine's tools, to run it, press what a new player would
   press, and look at the pictures. Get past the title screen. Play well, play badly, and do nothing for a while.
2. Note the moments a player goes through: what starts, what they do again and again, what goes right, what goes wrong, how it ends.
   About 5 to 10. Use a player's words, not the code's.
3. Only then find where each lives in the code (about and look help), and what tunes it.
4. Write one small file for each, leaving the files that are already there. .game/moments/short_name.toml:
     says = "what the player sees, hears and feels"
     also = ["other words people would use for it"]
     reach = "how to get there from the start, exact enough to repeat with the engine's tools"
     where = ["path/to/file:function"]
     values = ["kind:name"]
   and for the numbers that tune them, a kind of thing, such as .game/things/rule.toml:
     says = "what these are"
     files = "path/to/file"      # content files, or a code file with constants at its top level
     each = "value"              # or "entry" or "file"
   Only write what you saw happen. A moment you could not reach gets reach = "not reached: why". Write each file as soon as you
   know the moment, so that nothing is lost if you are stopped.
5. Call things(): it lists what to correct. Correct it until nothing is listed. Change nothing outside .game/.
