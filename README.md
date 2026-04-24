# EML4507 Project 2: Torque Arm Mass Minimization

This code was created by _Logan Dapp_ and was used for _Task 5_, which was
to find the best parameters for the "**Torque-Arm**" part, allowing the part to 
stay within the maximum allowable stress while minimizing its weight.

This code steals some code from some of my other projects and was cobbled together very quickly 
(for example, I used `asyncio` because I didn't realize that _ABAQUS_ couldn't run multiple _CAE_ 
instances in parallel), so don't expect this to be very pretty.

---
# Basic Functionality
If you want more information than I'm giving in this `README.md`, then you can always
use the `-h` option to see the arguments that I put into `argparse`. However,
I'll give you a brief rundown of the commands I used to generate the data in my report.

For the first half of the optimization cycle, I used something along the lines of the following
(note that I was using it as I was developing it, so some of the options and functionality changed).
```bat
python -m abaqus_optimizer 12.0 2.0 30.0 --resume
```
The three arguments following `abaqus_optimizer` are `x1`, `x2`, and `x3`, respectively.
The `--resume` flag just tells the application to try and look for its old `.jsonl` log file
(defaults to `logs/optimizer.data.jsonl`) and pick up where it left off, which is useful in case
of crashes or interruptions.

However, this configuration uses a forward difference because it uses 50% less
computation, but that comes with the drawback of being less accurate. That's where
the second command comes in.
```bat
python -m abaqus_optimizer 12.0 2.0 30.0 --resume --gradient-scheme central
```
The `--gradient-scheme central` just instructs my application to use a central difference
approximation, which is more stable, but it comes at the cost of being slower.

After running the optimizer for a sufficient amount of time (it will stop automatically),
I was able to extract the results with the following command.
```bat
python extract_optimizer_log.py logs/optimizer.data.jsonl    
```

I then took the output data and used it in a MATLAB script to create the plots in my report.

---
# Possible Problems

There's a couple of hiccups that I can foresee happening, so if something is not working for you,
please read through this first.

## _ABAQUS CAE_ Path
I develop and work on an _arm64_ processor, meaning _everything_ likely behaves differently on my system if you are working on an _x86_64_ processor.
If this script does not work for you, then there can be a couple of reasons. If you look, there
is a variable named `CAE_PATHS` in `abaqus_optimizer.wrapper.runtime`. I put the location of 
my _ABAQUS CAE_ launcher, but there's a good chance that yours may be different. If you can find the location of the _ABAQUS CAE_ launcher (generally a `.bat` file on Windows
or a bash script on Linux), you can add it to `CAE_PATHS`.

## `.cae` Files
I made this _specifically_ for **my** `project-2.cae` file. If you do parameter substitution differently,
my scripts will break irreparably. Please be warned. 

There isn't a ton of documentation on how to use 
_ABAQUS'_ Python library, but if you want to figure out how to do something, you can record a macro via
`File` > `Macro Manager`, then do whatever you want to automate. _ABAQUS_ will generate a python script which
you can just steal the functions out of.
