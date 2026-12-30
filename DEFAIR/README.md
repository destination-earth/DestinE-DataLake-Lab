---
title: "DEFAIR"
author: "EUMETSAT"
---

<img src="../img/DestinE-banner.jpg"
     alt="Destination Earth banner"
/>
**DEFAIR (Destination Earth Framework for AI-Ready Data)** learning materials. DEFAIR provides tools and workflows for preparing AI-ready datasets within the Destination Earth ecosystem.

This folder contains a collection of examples ranging from introductory tutorials to more structured machine learning use cases, helping you get started and explore DEFAIR's capabilities.


## DEFAIR Documentation

The official DEFAIR documentation is available within the DestinE Data Lake documentation:

- [DEFAIR documentation](https://destine-data-lake-docs.data.destination-earth.eu/en/latest/working_with_ai_in_the_data_lake/ai_ready_data_preparation/defair.html)


# Examples Overview

## Getting Started
- [DEDL_DEFAIR_quick_start.ipynb](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_quick_start.ipynb.ipynb) A hands-on introduction to DEFAIR covering the core concepts and APIs needed to start working with AI-ready Earth observation data.

- [DEDL_DEFAIR_Reading_geostationary_product](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_Reading_geostationary_product.ipynb)  Demonstrates how to read, explore, and visualize geostationary satellite products with DEFAIR.

- [DEDL_DEFAIR_Reading_polar_orbiter_products](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_Reading_polar_orbiter_products.ipynb) Demonstrates how to read and work with polar-orbiting satellite products using DEFAIR readers.

- [DEDL_DEFAIR_geo_leo_collocation](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_geo_leo_collocation.ipynb) Illustrates the collocation of geostationary and low-Earth-orbit (LEO) observations to build harmonized datasets.

- [DEDL_DEFAIR_Building_heterogeneous_data_cube_using_defair](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_Building_heterogeneous_data_cube_using_defair.ipynb) Demonstrates how to integrate multiple heterogeneous datasets into a common data cube using DEFAIR.

## Machine Learning Use Cases
- [LightningCast_create_data_cube_using_defair](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/LightningCast_create_data_cube_using_defair.ipynb) Builds the data cube required for the LightningCast use case by combining satellite and auxiliary datasets.
 **Goal**: Learn how to prepare structured training data for deep-learning applications with DEFAIR.

- [DEDL_DEFAIR_Lightning_nowcasting_prediction_with_DeepLearning](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_Lightning_nowcasting_prediction_with_DL.ipynb) Applies a deep-learning workflow to perform short-term lightning prediction using a DEFAIR-generated data cube.**Goal**: Demonstrate an end-to-end AI workflow, from data preparation to lightning nowcasting.

- [DEDL_DEFAIR_Custom_readers_lightning_and_fire](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/DEDL_DEFAIR_Custom_readers_lightning_and_fire.ipynb)
 Writes three custom DEFAIR readers for LSA SAF and H SAF products, then tests whether lightning is followed by more new fires over the Iberian Peninsula, and whether dry weather makes it more dangerous.
 **Goal**: Show how to extend DEFAIR with your own readers and use an AI-ready cube in an environmental study.
 The cube it uses is built in [Fire ignition cube preparation](https://github.com/destination-earth/DestinE-DataLake-Lab/blob/main/DEFAIR/notebooks_support/DEDL_DEFAIR_Fire_ignition_cube_preparation.ipynb).

## Prerequisites
 
To run these notebooks you will need:
 
- Python 3.10 or newer
- A configured DEFAIR environment, either:
    - [Locally](https://destine-data-lake-docs.data.destination-earth.eu/en/latest/working_with_ai_in_the_data_lake/ai_ready_data_preparation/installation/installation.html)
    - On [Insula](https://code.insula.destine.eu)
    - On the [DEDL STACK JupyterLab](https://jupyter.central.data.destination-earth.eu) platform

## DEFAIR environment prepared locally

[Install DEFAIR locally](https://destine-data-lake-docs.data.destination-earth.eu/en/latest/working_with_ai_in_the_data_lake/ai_ready_data_preparation/installation/installation.html)

## Running the notebooks on Insula

A subset of the notebooks in this notebooks is available to Insula users through the Insula Code environment:

https://code.insula.destine.eu/hub/

When opening a notebook, simply select **DataLake-lab (venv)** from the available kernels.
 
Insula provides a pre-configured kernel named **DataLake-lab (venv)**.
 
For most users, **no additional installation is required**. Simply open the notebook and select the **DataLake-lab (venv)** kernel from the JupyterLab kernel list.


## Runnning these notebooks in DEDL STACK JupyterLab

For most users, no additional installation is required. Depending on the environment, either select the **DEFAIR** kernel in JupyterLab or launch a server using the dedicated **DEFAIR image**.

# Troubleshooting

If you encounter any issues:

1. Log in to the [DESP platform](https://platform.destine.eu).
2. Open a support ticket at: https://platform.destine.eu/contact/
3. When submitting the ticket, select "Destination Earth Framework for preparing AI-Ready Data (DEFAIR)" as the involved service.
4. The support team will assist you in diagnosing and resolving the issue.
   



> 💡 **Keeping notebooks up to date**
>
> To ensure you are using the latest versions of the notebooks available in this repository, you may occasionally need to update your local clone.
>
> If you have modified notebooks locally, Git may not automatically replace them with newer versions from the repository. To reset your local copy and retrieve the latest notebook versions:
>
> 1. Select the file or notebook within the repository in the left file browser.
> 2. Open **Git** from the top menu.
> 3. Choose **Reset to Remote**.
>
> This action discards all local changes and makes your local files match the corresponding branch on the remote repository.
>
> **Warning:** Any local modifications to notebooks or other files will be permanently lost.
>