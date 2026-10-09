import matplotlib.pyplot as plt
import pandas as pd

def view_activity(df, routes=None, focus_years=None):

    years_to_compare = [2023, 2024, 2025, 2026]
    
    
    if focus_years is None:
        years_to_compare = [2023, 2024, 2025, 2026]
    else:
        years_to_compare = focus_years
    chunk_size = 10

    # 1. Rank ALL routes by total frequency (most active to least active)
    

    if len(df[df["Total Seats"] == 0]) != 0:
        print("use df_classified only")
        return
    
    if not routes:
        all_routes = (
            df.groupby(['Departure City', 'Airline Name'])
            .size()
            .sort_values(ascending=False)
            .index.tolist()
        )
    else:
        all_routes = routes

    total_routes = len(all_routes)

    # 2. Loop through all routes in batches of 10
    for start_idx in range(0, total_routes, chunk_size):
        end_idx = min(start_idx + chunk_size, total_routes)
        chunk_routes = all_routes[start_idx:end_idx]
        num_routes_in_chunk = len(chunk_routes)

        # Dynamic height scales with the number of routes in the batch
        fig_height = max(4, num_routes_in_chunk * 0.5)
        fig, axes = plt.subplots(
            1, len(years_to_compare), figsize=(16, fig_height), sharey=True
        )

        # Ensure axes is iterable even if comparing a single year
        if len(years_to_compare) == 1:
            axes = [axes]

        for ax, year in zip(axes, years_to_compare):
            # Filter data for current year
            date_mask = df["Date"].dt.year == year
            df_year = df[date_mask]

            route_dates_dict = (
                df_year.groupby(['Departure City', 'Airline Name'])['Date']
                .apply(list)
                .to_dict()
            )

            labels = []
            date_lists = []

            for route in chunk_routes:
                route_name = f"{route[0]} - {route[1]}"
                labels.append(route_name)

                dates = route_dates_dict.get(route, [])
                day_of_year = [d.dayofyear for d in dates]
                date_lists.append(day_of_year)

            # Plot events for current batch
            ax.eventplot(
                date_lists,
                lineoffsets=range(num_routes_in_chunk),
                linelengths=0.8,
                color='black',
            )

            ax.set_title(
                f"{year} (Routes {start_idx + 1}-{end_idx} of {total_routes})",
                fontsize=12,
            )
            ax.set_xlabel("Day of the Year (1-365)", fontsize=10)
            ax.set_xlim(1, 366)

            ax.set_yticks(range(num_routes_in_chunk))
            ax.set_yticklabels(labels)

        plt.tight_layout()
        plt.show()
        
        
        
def view_route_window(
    df,
    example,
    T=60,
    P=30,
    focus_year=None,
):
    """
    Colors:
        black = operations outside selected sample
        blue  = T-day historical context
        green = P-day prediction window

    focus_year:
        None -> plot 2023, 2024, 2025, 2026
        2025 -> plot only 2025
    """

    if focus_year is None:
        years_to_compare = [2023, 2024, 2025, 2026]
    else:
        years_to_compare = [int(focus_year)]

    country, city, airline = example["route"]

    context_start = pd.Timestamp(example["context_start"])
    prediction_start = pd.Timestamp(example["prediction_start"])

    context_end = prediction_start - pd.Timedelta(days=1)
    prediction_end = (
        prediction_start
        + pd.Timedelta(days=P - 1)
    )

    route_df = df[
        (df["Departure Country Name"] == country)
        & (df["Departure City"] == city)
        & (df["Airline Name"] == airline)
    ].copy()

    if route_df.empty:
        print("Route not found:", example["route"])
        return

    route_df["Date"] = pd.to_datetime(route_df["Date"])

    # Keep operational rows only
    route_df = route_df[
        route_df["Total Seats"] > 0
    ]

    # --------------------------------------------------
    # Plot dimensions
    # --------------------------------------------------

    if focus_year is None:
        figsize = (16, 4)
    else:
        figsize = (12, 2.5)

    fig, axes = plt.subplots(
        1,
        len(years_to_compare),
        figsize=figsize,
        sharey=True,
    )

    # plt.subplots returns a single Axes when n=1
    if len(years_to_compare) == 1:
        axes = [axes]

    # --------------------------------------------------
    # Plot each year
    # --------------------------------------------------

    for ax, year in zip(axes, years_to_compare):

        df_year = route_df[
            route_df["Date"].dt.year == year
        ]

        black_dates = df_year[
            (df_year["Date"] < context_start)
            | (df_year["Date"] > prediction_end)
        ]["Date"]

        blue_dates = df_year[
            df_year["Date"].between(
                context_start,
                context_end,
            )
        ]["Date"]

        green_dates = df_year[
            df_year["Date"].between(
                prediction_start,
                prediction_end,
            )
        ]["Date"]

        black_days = [d.dayofyear for d in black_dates]
        blue_days = [d.dayofyear for d in blue_dates]
        green_days = [d.dayofyear for d in green_dates]

        if black_days:
            ax.eventplot(
                [black_days],
                lineoffsets=[0],
                linelengths=0.8,
                color="black",
            )

        if blue_days:
            ax.eventplot(
                [blue_days],
                lineoffsets=[0],
                linelengths=0.8,
                color="blue",
            )

        if green_days:
            ax.eventplot(
                [green_days],
                lineoffsets=[0],
                linelengths=0.8,
                color="green",
            )

        ax.set_title(str(year), fontsize=12)
        ax.set_xlabel("Day of the Year (1-365)")
        ax.set_xlim(1, 366)
        ax.set_ylim(-0.5, 0.5)

        ax.set_yticks([0])

        if year == years_to_compare[0]:
            ax.set_yticklabels([
                f"{city} - {airline}"
            ])

    fig.suptitle(
        f"{country} | {city} - {airline}\n"
        f"Context: {context_start.date()} → {context_end.date()} | "
        f"Prediction: {prediction_start.date()} → {prediction_end.date()}",
        fontsize=12,
    )

    plt.tight_layout()
    plt.show()

    # --------------------------------------------------
    # Summary
    # --------------------------------------------------

    n_context_ops = route_df[
        route_df["Date"].between(
            context_start,
            context_end,
        )
    ].shape[0]

    n_prediction_ops = route_df[
        route_df["Date"].between(
            prediction_start,
            prediction_end,
        )
    ].shape[0]

    print(f"Context operations:    {n_context_ops}/{T}")
    print(f"Prediction operations: {n_prediction_ops}/{P}")

    if "p2p_mae" in example:
        print(f"P2P MAE:               {example['p2p_mae']:.2f}")

    if "p2p_wape" in example:
        print(f"P2P WAPE:              {100 * example['p2p_wape']:.2f}%")

    if "p2p_bias" in example:
        print(f"P2P bias:              {example['p2p_bias']:+.2f}")