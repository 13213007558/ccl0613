# Visualize label assignment

This tutorial explains how to visualize your label asssignment result when training with YOLOX.

## 1. Visualization command

We provide a visualization tool to help you visualize your label assignment result. You can find it in [`tools/visualize_assign.py`](../tools/visualize_assign.py).

Here is an example of command to visualize your label assignment result:

```shell
python3 tools/visualize_assign.py -f /path/to/your/exp.py -d 1 -b 8 --max-batch 2
```

`max-batch` here means the maximum number of batches to visualize. The default value is 1, which means only the first batch will be visualized.

Before the visualization starts, the tool prints a short plan summarizing which exp is used, how many batches will be processed at most, and where the results will be saved. If you only want to preview this plan without actually running, add `--dry-run`:

```shell
python3 tools/visualize_assign.py -f /path/to/your/exp.py -d 1 -b 8 --max-batch 2 --dry-run
```

By the way, the mosaic augmentation is used in default dataloader, so you can also see the mosaic result here.

After running the command, the logger will show you where the visualization result is saved, let's open it and into the step 2.

## 2. Check the visualization result

Here is an example of visualization result:
<div align="center"><img src="../assets/assignment.png" width="640"></div>

Those dots in one box is the matched anchor of gt box. **The color of dots is the same as the color of the box** to help you determine which object is assigned to the anchor. Note the box and dots are **instance level** visualization, which means the same class may have different colors.  
**If the gt box doesn't match any anchor, the box will be marked as red and the red text "unmatched" will be drawn over the box**.

Please feel free to open an issue if you have any questions.
